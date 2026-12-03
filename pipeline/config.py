"""Настройки пайплайна: пути, LLM-профили по этапам, переменные окружения"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv необязателен
    pass

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
PROMPTS_DIR = ROOT / "pipeline" / "prompts"
SCHEMAS_DIR = ROOT / "schemas"
ARTIFACTS_ROOT = Path(os.getenv("ARTIFACTS_DIR", ROOT / "artifacts"))
RUNS_DIR = ARTIFACTS_ROOT / "runs"
LATEST_LINK = ARTIFACTS_ROOT / "latest"
# Папка текущего прогона; выставляется в run_pipeline.py через use_run()
ARTIFACTS_DIR = ARTIFACTS_ROOT
GENERATED_TESTS_DIR = ROOT / "tests" / "generated"

CHECKLIST_PATH = Path(os.getenv("CHECKLIST_PATH", INPUT_DIR / "checklist.md"))

API_BASE_URL = os.getenv("API_BASE_URL", "https://restful-booker.herokuapp.com")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek/deepseek-chat")
LLM_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "180"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))


@dataclass(frozen=True)
class LlmProfile:
    temperature: float
    max_tokens: int


# Свой профиль на каждый этап: творческие этапы теплее, структурные - холоднее
LLM_PROFILES: dict[str, LlmProfile] = {
    "scenarios": LlmProfile(temperature=0.4, max_tokens=4096),
    "testcases": LlmProfile(temperature=0.1, max_tokens=8192),
    "autotests": LlmProfile(temperature=0.1, max_tokens=8192),
    "code_review": LlmProfile(temperature=0.2, max_tokens=4096),
    "bug_reports": LlmProfile(temperature=0.1, max_tokens=4096),
    "summary": LlmProfile(temperature=0.3, max_tokens=4096),
}


def list_runs() -> list[Path]:
    """Прогоны от старых к новым (имя папки = дата и время)"""
    if not RUNS_DIR.exists():
        return []
    return sorted(p for p in RUNS_DIR.iterdir() if p.is_dir())


def use_run(run_id: str) -> Path:
    """Делает папку прогона текущей и обновляет ссылку artifacts/latest"""
    global ARTIFACTS_DIR
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    ARTIFACTS_DIR = run_dir
    try:
        if LATEST_LINK.is_symlink() or LATEST_LINK.exists():
            LATEST_LINK.unlink()
        LATEST_LINK.symlink_to(Path("runs") / run_id, target_is_directory=True)
    except OSError:  # Windows без прав на symlink
        pass
    (ARTIFACTS_ROOT / "latest_run.txt").write_text(run_id + "\n", encoding="utf-8")
    return run_dir


def artifact(name: str) -> Path:
    """Путь к артефакту; папки создаются автоматически"""
    path = ARTIFACTS_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
