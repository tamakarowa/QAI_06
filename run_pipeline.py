"""AI QA pipeline: оркестратор этапов

Примеры:
    python run_pipeline.py                     # полный цикл
    python run_pipeline.py --intent testcases  # только PII -> сценарии -> тест-кейсы
    python run_pipeline.py --only lint review  # отдельные этапы
    python run_pipeline.py --from run_tests    # продолжить с этапа
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime

from pipeline import config, stages
from pipeline.config import artifact

STAGES: dict[str, Callable[[], None]] = {
    "pii": stages.stage_pii,
    "scenarios": stages.stage_scenarios,
    "testcases": stages.stage_testcases,
    "autotests": stages.stage_autotests,
    "lint": stages.stage_lint,
    "review": stages.stage_code_review,
    "run_tests": stages.stage_run_tests,
    "allure": stages.stage_allure_report,
    "analyze": stages.stage_analyze,
}

# Маршруты (intent) - как в агентском режиме у референса, но явно через CLI
INTENTS: dict[str, list[str]] = {
    "full": list(STAGES),
    "pii": ["pii"],
    "scenarios": ["pii", "scenarios"],
    "testcases": ["pii", "scenarios", "testcases"],
    "tests_only": ["lint", "run_tests", "allure", "analyze"],  # прогон уже готовых тестов
}


def setup_logging() -> None:
    fmt = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    logging.basicConfig(
        level=logging.INFO,
        format=fmt,
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(artifact("logs/pipeline.log"), encoding="utf-8"),
        ],
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--intent", choices=INTENTS, default="full")
    group.add_argument("--only", nargs="+", choices=STAGES, help="запустить только эти этапы")
    group.add_argument("--from", dest="start", choices=STAGES, help="начать с этапа")
    parser.add_argument(
        "--run",
        help="id прогона (папка в artifacts/runs). По умолчанию: новый для полного "
        "прогона и --intent, последний для --only/--from",
    )
    args = parser.parse_args()

    if args.only:
        plan = [s for s in STAGES if s in args.only]
    elif args.start:
        names = list(STAGES)
        plan = names[names.index(args.start) :]
    else:
        plan = INTENTS[args.intent]

    resume = bool(args.only or args.start)
    if args.run:
        run_id = args.run
    elif resume and config.list_runs():
        run_id = config.list_runs()[-1].name
    else:
        run_id = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    run_dir = config.use_run(run_id)

    setup_logging()
    log = logging.getLogger("pipeline")
    log.info("Прогон: %s -> %s", run_id, run_dir)
    log.info(
        "План: %s | model=%s | api=%s", " -> ".join(plan), config.LLM_MODEL, config.API_BASE_URL
    )

    stage_results: list[dict[str, object]] = []
    run_info: dict[str, object] = {
        "run_id": run_id,
        "started_at": datetime.now(UTC).isoformat(),
        "model": config.LLM_MODEL,
        "api": config.API_BASE_URL,
        "stages": stage_results,
    }
    exit_code = 0
    for name in plan:
        started = time.monotonic()
        log.info("===== Этап: %s =====", name)
        try:
            STAGES[name]()
            status = "ok"
        except Exception as exc:  # noqa: BLE001 - фиксируем любой сбой этапа
            log.exception("Этап %s упал: %s", name, exc)
            status = f"failed: {exc}"
            exit_code = 1
        stage_results.append(
            {"stage": name, "status": status, "duration_s": round(time.monotonic() - started, 1)}
        )
        if exit_code:
            break

    artifact("00_run_info.json").write_text(
        json.dumps(run_info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log.info("Готово. Артефакты: %s", config.ARTIFACTS_DIR)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
