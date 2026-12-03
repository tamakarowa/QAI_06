"""Этапы пайплайна. Каждый этап читает артефакты предыдущих и пишет свои в artifacts/"""

from __future__ import annotations

import ast
import json
import logging
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from pipeline import config, pii_masker
from pipeline.config import artifact
from pipeline.llm_client import ask_json, chat, load_prompt, strip_fences

log = logging.getLogger("pipeline")

GENERATED_FILE = config.GENERATED_TESTS_DIR / "test_generated_api.py"


def _write(name: str, content: str) -> Path:
    path = artifact(name)
    path.write_text(content, encoding="utf-8")
    log.info(
        "Артефакт: %s", path.relative_to(config.ROOT) if path.is_relative_to(config.ROOT) else path
    )
    return path


def _write_json(name: str, data: Any) -> Path:
    return _write(name, json.dumps(data, ensure_ascii=False, indent=2))


def _read(name: str) -> str:
    path = config.ARTIFACTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Нет артефакта {path} - сначала запустите предыдущий этап")
    return path.read_text(encoding="utf-8")


def _schema(name: str) -> dict[str, Any]:
    return json.loads((config.SCHEMAS_DIR / name).read_text(encoding="utf-8"))


def _unwrap_md(text: str) -> str:
    """Снимает обертку ```markdown ... ```, если LLM завернула весь ответ"""
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        return strip_fences(stripped)
    return stripped


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    log.info("$ %s", " ".join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, cwd=config.ROOT)


# 1-2. Чек-лист + PII --------------------------------------------------------
def stage_pii() -> None:
    raw = config.CHECKLIST_PATH.read_text(encoding="utf-8")
    masked, report = pii_masker.mask(raw)
    _write("01_masked_checklist.md", masked)
    _write_json("01_pii_report.json", report.to_dict())
    if report.found:
        log.warning("Найдено PII: %d %s - замаскировано", report.total, report.by_type)
    else:
        log.info("PII не найдено")


# 3. Тестовые сценарии -------------------------------------------------------
def stage_scenarios() -> None:
    prompt = load_prompt("01_scenarios.md", CHECKLIST=_read("01_masked_checklist.md"))
    # Контрольная проверка: в LLM не должно уйти ничего, что маскер считает PII
    _, leak = pii_masker.mask(prompt)
    if leak.found:
        raise RuntimeError(f"В промпте осталось PII: {leak.by_type}")
    _write("02_scenarios.md", chat(prompt, "scenarios"))


# 4. JSON тест-кейсы ---------------------------------------------------------
def stage_testcases() -> None:
    schema = _schema("testcases.schema.json")
    prompt = load_prompt(
        "02_testcases.md",
        SCHEMA=json.dumps(schema, ensure_ascii=False),
        SCENARIOS=_read("02_scenarios.md"),
    )
    data = ask_json(prompt, "testcases", schema)
    _write_json("03_testcases.json", data)
    log.info("Тест-кейсов: %d", len(data["testcases"]))


# 5. Автотесты ---------------------------------------------------------------
def _check_code(code: str) -> str:
    """Синтаксис + ruff по сгенерированному коду. Пустая строка - ошибок нет"""
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return f"SyntaxError: {exc}"
    GENERATED_FILE.write_text(code, encoding="utf-8")
    res = _run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--output-format=concise",
            str(GENERATED_FILE.relative_to(config.ROOT)),
        ]
    )
    return "" if res.returncode == 0 else res.stdout.strip()


def stage_autotests() -> None:
    config.GENERATED_TESTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.GENERATED_TESTS_DIR / "__init__.py").touch()
    testcases = _read("03_testcases.json")
    code = strip_fences(chat(load_prompt("03_autotests.md", TESTCASES=testcases), "autotests"))
    # Сначала безопасные автоисправления ruff (импорты, форматирование)
    GENERATED_FILE.write_text(code, encoding="utf-8")
    _run([sys.executable, "-m", "ruff", "check", "--fix", "--quiet", str(GENERATED_FILE)])
    _run([sys.executable, "-m", "ruff", "format", "--quiet", str(GENERATED_FILE)])
    code = GENERATED_FILE.read_text(encoding="utf-8")

    for attempt in range(config.LLM_MAX_RETRIES):
        errors = _check_code(code)
        if not errors:
            break
        log.warning("Автотесты не прошли проверку (попытка %d):\n%s", attempt + 1, errors)
        code = strip_fences(
            chat(load_prompt("03b_autotests_fix.md", ERRORS=errors, CODE=code), "autotests")
        )
    else:
        _check_code(code)

    GENERATED_FILE.write_text(code, encoding="utf-8")
    shutil.copy(GENERATED_FILE, artifact("04_generated_tests/test_generated_api.py"))
    tests = [
        n.name
        for n in ast.walk(ast.parse(code))
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    ]
    log.info("Сгенерировано автотестов: %d", len(tests))


# 6. Линтинг и статический анализ -------------------------------------------
def stage_lint() -> None:
    target = str(GENERATED_FILE.relative_to(config.ROOT))
    checks = {
        "ruff check (pyflakes, pycodestyle, bugbear, isort, pytest-style)": [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--output-format=concise",
            target,
        ],
        "ruff format --check": [sys.executable, "-m", "ruff", "format", "--check", target],
        "mypy (типы)": [
            sys.executable,
            "-m",
            "mypy",
            target,
            "tests/api_client.py",
            "tests/conftest.py",
        ],
    }
    parts, summary = [], {}
    for title, cmd in checks.items():
        res = _run(cmd)
        ok = res.returncode == 0
        summary[title] = "passed" if ok else "issues"
        out = (res.stdout + res.stderr).strip() or "ok"
        parts.append(f"## {title}: {'PASSED' if ok else 'ISSUES'}\n```\n{out}\n```")
    _write("05_lint_report.md", "# Static analysis\n\n" + "\n\n".join(parts))
    _write_json("05_lint_summary.json", summary)


# 7. AI code review -----------------------------------------------------------
def stage_code_review() -> None:
    prompt = load_prompt(
        "04_code_review.md",
        TESTCASES=_read("03_testcases.json"),
        LINT_REPORT=_read("05_lint_report.md"),
        CODE=GENERATED_FILE.read_text(encoding="utf-8"),
    )
    _write("06_code_review.md", _unwrap_md(chat(prompt, "code_review")))


# 8. Запуск автотестов ------------------------------------------------------
def stage_run_tests() -> None:
    results = config.ARTIFACTS_DIR / "allure-results"
    shutil.rmtree(results, ignore_errors=True)
    log_file = artifact("logs/pytest.log")
    res = _run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(config.GENERATED_TESTS_DIR),
            f"--alluredir={results}",
            f"--junitxml={artifact('07_junit.xml')}",
            f"--log-file={log_file}",
            "--log-file-level=INFO",
            "-p",
            "no:cacheprovider",
            "-rA",
            "--tb=short",
        ]
    )
    _write("logs/pytest_console.log", res.stdout + res.stderr)
    _write_allure_environment(results)
    # Упавшие тесты - не ошибка пайплайна: дальше их разбирает LLM
    log.info("pytest завершился с кодом %d", res.returncode)
    if res.returncode not in (0, 1):
        log.error("pytest не смог запустить тесты:\n%s", res.stdout[-3000:])


def _write_allure_environment(results: Path) -> None:
    results.mkdir(parents=True, exist_ok=True)
    (results / "environment.properties").write_text(
        f"API={config.API_BASE_URL}\nLLM={config.LLM_MODEL}\nPython={sys.version.split()[0]}\n",
        encoding="utf-8",
    )


# 9. Allure-отчет -------------------------------------------------------------
def _copy_allure_history(results: Path) -> None:
    """Переносит history из предыдущего отчета - в Allure появятся тренды по прогонам"""
    previous = [r for r in config.list_runs() if r != config.ARTIFACTS_DIR]
    for run in reversed(previous):
        history = run / "allure-report" / "history"
        if history.is_dir():
            shutil.copytree(history, results / "history", dirs_exist_ok=True)
            log.info("Allure history взята из прогона %s", run.name)
            return


def stage_allure_report() -> None:
    results = config.ARTIFACTS_DIR / "allure-results"
    allure_bin = shutil.which("allure")
    if not allure_bin:
        log.warning(
            "Allure CLI не найден - пропускаю HTML-отчет (allure-results сохранены). "
            "Установка: https://allurereport.org/docs/install/"
        )
        return
    _copy_allure_history(results)
    res = _run(
        [
            allure_bin,
            "generate",
            str(results),
            "-o",
            str(config.ARTIFACTS_DIR / "allure-report"),
            "--clean",
        ]
    )
    if res.returncode != 0:
        log.error("allure generate: %s", res.stderr)


# 10. Анализ результатов: баг-репорты + QA summary ---------------------------
def _parse_junit() -> tuple[dict[str, Any], list[dict[str, str]], list[dict[str, str]]]:
    root = ET.parse(config.ARTIFACTS_DIR / "07_junit.xml").getroot()
    stats = {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "time_s": 0.0}
    results, failures = [], []
    for case in root.iter("testcase"):
        stats["tests"] += 1
        stats["time_s"] += float(case.get("time", 0))
        name = case.get("name", "")
        status = "passed"
        for tag, st in (("failure", "failed"), ("error", "errors"), ("skipped", "skipped")):
            node = case.find(tag)
            if node is not None:
                status = st
                if st in ("failed", "errors"):
                    failures.append(
                        {
                            "test": name,
                            "kind": tag,
                            "message": (node.get("message") or "")[:500],
                            "details": (node.text or "")[-1500:],
                            "log": (
                                (case.findtext("system-err") or "")
                                + (case.findtext("system-out") or "")
                            )[-3000:],
                        }
                    )
                break
        stats[status] += 1
        results.append({"test": name, "status": status})
    stats["pass_rate_%"] = round(100 * stats["passed"] / stats["tests"], 1) if stats["tests"] else 0
    stats["time_s"] = round(stats["time_s"], 1)
    return stats, results, failures


def _failure_logs(failures: list[dict[str, str]]) -> str:
    """Логи запросов упавших тестов из pytest.log"""
    chunks = [f"### {f['test']}\n{f['log'] or 'лог не перехвачен'}" for f in failures]
    return "\n\n".join(chunks)[:20000] or "нет"


_PRIORITY_BY_SEVERITY = {
    "blocker": "high",
    "critical": "high",
    "major": "high",
    "minor": "medium",
    "trivial": "low",
}


def _normalize_bugs(data: dict[str, Any]) -> dict[str, Any]:
    """Детерминированные правила поверх ответа LLM: не доверяем ей приоритеты"""
    for bug in data.get("bugs", []):
        if bug["classification"] != "product_bug":
            bug["severity"], bug["priority"] = "minor", "low"
        else:
            bug["priority"] = _PRIORITY_BY_SEVERITY[bug["severity"]]
    data["status"] = "BUGS_FOUND" if data.get("bugs") else "NO_BUGS_FOUND"
    return data


def stage_analyze() -> None:
    stats, results, failures = _parse_junit()
    _write_json("08_test_results.json", {"stats": stats, "results": results})
    testcases = json.loads(_read("03_testcases.json"))["testcases"]
    tc_short = [
        {
            "id": t["id"],
            "checklist_item": t["checklist_item"],
            "title": t["title"],
            "method": t["method"],
            "endpoint": t["endpoint"],
            "steps": t["steps"],
            "expected_result": t["expected_result"],
        }
        for t in testcases
    ]

    if failures:
        schema = _schema("bug_reports.schema.json")
        failures_brief = [{k: v for k, v in f.items() if k != "log"} for f in failures]
        bugs = ask_json(
            load_prompt(
                "05_bug_reports.md",
                SCHEMA=json.dumps(schema, ensure_ascii=False),
                ENVIRONMENT=f"Restful Booker API ({config.API_BASE_URL}), Python {sys.version.split()[0]}",
                TESTCASES=json.dumps(tc_short, ensure_ascii=False),
                FAILURES=json.dumps(failures_brief, ensure_ascii=False, indent=1),
                LOG=_failure_logs(failures),
            ),
            "bug_reports",
            schema,
        )
        bugs = _normalize_bugs(bugs)
    else:
        bugs = {"status": "NO_BUGS_FOUND", "bugs": []}
    _write_json("09_bug_reports.json", bugs)

    review = config.ARTIFACTS_DIR / "06_code_review.md"
    summary = chat(
        load_prompt(
            "06_qa_summary.md",
            STATS=json.dumps(stats, ensure_ascii=False),
            TESTCASES=json.dumps(
                [{k: t[k] for k in ("id", "checklist_item", "title")} for t in testcases],
                ensure_ascii=False,
            ),
            RESULTS=json.dumps(results, ensure_ascii=False),
            BUGS=json.dumps(bugs, ensure_ascii=False),
            REVIEW=review.read_text(encoding="utf-8")[:3000]
            if review.exists()
            else "не проводилось",
            PII=_read("01_pii_report.json")[:1500],
        ),
        "summary",
    )
    _write("10_qa_summary.md", _unwrap_md(summary))
