import json

import pytest

from pipeline import config, pii_masker
from pipeline.llm_client import extract_json, load_prompt

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "pii_type"),
    [
        ("пишите на ivan.petrov@mail.ru", "EMAIL"),
        ("телефон +7 916 123-45-67", "PHONE"),
        ("телефон 8 (903) 555-12-34", "PHONE"),
        ("карта 4111 1111 1111 1111", "CARD"),
        ("password: Qwerty!2024", "PASSWORD"),
        ("гость: Иван Петров", "NAME"),
        ("паспорт 4510 123456", "PASSPORT"),
        ("СНИЛС 112-233-445 95", "SNILS"),
        ("api_key=abcdEFGH1234567890xyz", "SECRET"),
    ],
)
def test_pii_detected_and_masked(text: str, pii_type: str) -> None:
    masked, report = pii_masker.mask(text)
    assert report.by_type.get(pii_type) == 1, report.by_type
    assert f"<{pii_type}_1>" in masked


def test_card_with_invalid_luhn_is_not_masked() -> None:
    _, report = pii_masker.mask("заказ 4111 1111 1111 1112")
    assert "CARD" not in report.by_type


def test_same_value_gets_same_placeholder() -> None:
    masked, _ = pii_masker.mask("a@b.com и снова a@b.com, другой c@d.org")
    assert masked.count("<EMAIL_1>") == 2
    assert "<EMAIL_2>" in masked


def test_report_does_not_contain_raw_values() -> None:
    _, report = pii_masker.mask("email ivan@mail.ru, password: secret123")
    dumped = json.dumps(report.to_dict(), ensure_ascii=False)
    assert "ivan@mail.ru" not in dumped
    assert "secret123" not in dumped


def test_business_data_is_not_masked() -> None:
    text = "GET /booking/{id} возвращает 404, totalprice 150, дата 2027-01-10"
    masked, report = pii_masker.mask(text)
    assert not report.found
    assert masked == text


def test_checklist_has_no_pii_after_masking() -> None:
    raw = config.CHECKLIST_PATH.read_text(encoding="utf-8")
    masked, report = pii_masker.mask(raw)
    assert report.found
    _, second = pii_masker.mask(masked)
    assert not second.found, second.by_type


@pytest.mark.parametrize(
    "answer",
    [
        '{"a": 1}',
        '```json\n{"a": 1}\n```',
        'Вот результат:\n{"a": 1}\nГотово',
    ],
)
def test_extract_json_from_llm_answer(answer: str) -> None:
    assert extract_json(answer) == {"a": 1}


def test_all_prompts_have_known_placeholders() -> None:
    prompt = load_prompt("01_scenarios.md", CHECKLIST="x")
    assert "{{" not in prompt


def test_unwrap_markdown_fence() -> None:
    from pipeline.stages import _unwrap_md

    assert _unwrap_md("```markdown\n# QA\ntext\n```") == "# QA\ntext"
    assert _unwrap_md("# QA\n```python\nx = 1\n```") == "# QA\n```python\nx = 1\n```"


def test_bug_priorities_are_normalized() -> None:
    from pipeline.stages import _normalize_bugs

    data = {
        "status": "BUGS_FOUND",
        "bugs": [
            {"classification": "test_bug", "severity": "major", "priority": "high"},
            {"classification": "product_bug", "severity": "minor", "priority": "high"},
            {"classification": "product_bug", "severity": "major", "priority": "low"},
        ],
    }
    bugs = _normalize_bugs(data)["bugs"]
    assert (bugs[0]["severity"], bugs[0]["priority"]) == ("minor", "low")
    assert bugs[1]["priority"] == "medium"
    assert bugs[2]["priority"] == "high"
