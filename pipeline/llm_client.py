"""Клиент OpenRouter (OpenAI-совместимый API) + утилиты для разбора ответов LLM"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import requests

from pipeline import config

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Ты senior QA automation инженер. Отвечай строго в запрошенном формате, "
    "без лишних пояснений. Не выдумывай факты, которых нет во входных данных."
)


class LlmError(RuntimeError):
    pass


def chat(prompt: str, stage: str, system: str = SYSTEM_PROMPT) -> str:
    """Отправляет промпт в LLM с профилем этапа и возвращает текст ответа"""
    if not config.LLM_API_KEY:
        raise LlmError("Не задан OPENROUTER_API_KEY (см. .env.example)")

    profile = config.LLM_PROFILES[stage]
    payload = {
        "model": config.LLM_MODEL,
        "temperature": profile.temperature,
        "max_tokens": profile.max_tokens,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {config.LLM_API_KEY}",
        "Content-Type": "application/json",
        "X-Title": "AI QA Pipeline",
    }

    last_error: Exception | None = None
    for attempt in range(1, 4):  # сетевые повторы с паузой
        try:
            started = time.monotonic()
            resp = requests.post(
                f"{config.LLM_BASE_URL}/chat/completions",
                json=payload,
                headers=headers,
                timeout=config.LLM_TIMEOUT,
            )
            if resp.status_code in (429, 500, 502, 503, 504):
                raise LlmError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"] or ""
            log.info(
                "LLM [%s] ok за %.1fs, model=%s, usage=%s",
                stage,
                time.monotonic() - started,
                config.LLM_MODEL,
                data.get("usage"),
            )
            return content.strip()
        except (requests.RequestException, LlmError, KeyError, ValueError) as exc:
            last_error = exc
            log.warning("LLM [%s] попытка %d не удалась: %s", stage, attempt, exc)
            time.sleep(2 * attempt)
    raise LlmError(f"LLM [{stage}] недоступна: {last_error}")


def load_prompt(name: str, **values: str) -> str:
    """Читает шаблон из pipeline/prompts и подставляет {{PLACEHOLDER}}"""
    text = (config.PROMPTS_DIR / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    leftovers = re.findall(r"\{\{[A-Z_]+\}\}", text)
    if leftovers:
        raise ValueError(f"В промпте {name} не заполнены: {leftovers}")
    return text


_FENCE = re.compile(r"```(?:[a-zA-Z0-9_+-]*)\s*\n(.*?)```", re.DOTALL)


def strip_fences(text: str) -> str:
    """Достает содержимое первого ```блока```, если LLM его добавила"""
    match = _FENCE.search(text)
    return match.group(1).strip() if match else text.strip()


def extract_json(text: str) -> Any:
    """Парсит JSON из ответа LLM: снимает markdown и мусор вокруг объекта"""
    body = strip_fences(text)
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (body.find("{"), body.find("[")) if i != -1]
    if not starts:
        raise ValueError("В ответе LLM нет JSON")
    start = min(starts)
    end = max(body.rfind("}"), body.rfind("]"))
    return json.loads(body[start : end + 1])


def ask_json(prompt: str, stage: str, schema: dict[str, Any]) -> Any:
    """Запрашивает JSON и валидирует его по схеме.

    При невалидном ответе повторяет запрос, добавляя в промпт текст ошибки
    (до LLM_MAX_RETRIES повторов)
    """
    from jsonschema import Draft202012Validator

    validator = Draft202012Validator(schema)
    current = prompt
    for attempt in range(config.LLM_MAX_RETRIES + 1):
        answer = chat(current, stage)
        try:
            data = extract_json(answer)
            errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
            if not errors:
                return data
            problems = "\n".join(
                f"- {'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:15]
            )
        except (ValueError, json.JSONDecodeError) as exc:
            problems = f"- ответ не является валидным JSON: {exc}"
        log.warning("[%s] невалидный JSON (попытка %d):\n%s", stage, attempt + 1, problems)
        current = (
            f"{prompt}\n\nТвой предыдущий ответ не прошел валидацию:\n{problems}\n"
            "Исправь ошибки и верни только валидный JSON"
        )
    raise LlmError(f"[{stage}] LLM не вернула валидный JSON после повторов")
