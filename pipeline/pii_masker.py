"""Поиск и маскирование персональных данных (PII) перед отправкой текста в LLM

Каждое найденное значение заменяется стабильным плейсхолдером вида <EMAIL_1>:
одинаковые значения получают один и тот же плейсхолдер, поэтому смысл чек-листа
для LLM сохраняется. Сами значения в отчет не попадают - только тип, строка и хэш
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field


def luhn_valid(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


@dataclass(frozen=True)
class PiiRule:
    type: str
    pattern: re.Pattern[str]
    group: int = 0  # какую группу маскировать (для "ключ: значение" - только значение)
    validator: Callable[[str], bool] | None = None


# Порядок важен: сначала более специфичные правила
RULES: list[PiiRule] = [
    PiiRule(
        "SECRET",
        re.compile(
            r"(?i)(?:api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|"
            r"bearer)\s*[:=]?\s*[\"']?([A-Za-z0-9._~+/=-]{16,})"
        ),
        group=1,
    ),
    PiiRule(
        "PASSWORD",
        re.compile(r"(?i)(?:password|пароль|passwd|pwd)\s*[:=]\s*[\"']?([^\s\"',;)]+)"),
        group=1,
    ),
    PiiRule("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    PiiRule("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")),
    PiiRule(
        "CARD",
        re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"),
        validator=luhn_valid,
    ),
    PiiRule("SNILS", re.compile(r"(?<!\d)\d{3}-\d{3}-\d{3}[ -]?\d{2}(?!\d)")),
    PiiRule(
        "PASSPORT",
        re.compile(
            r"(?i)(?:паспорт\w*|passport)(?:\s*(?:№|no\.?|номер))?\s*[:]?\s*(\d{2}\s?\d{2}\s?\d{6}|[A-Z]{1,2}\d{6,8})"
        ),
        group=1,
    ),
    PiiRule(
        "PHONE",
        re.compile(r"(?<![\w+])\+?\d[\d\s\-()]{8,}\d(?!\w)"),
        validator=lambda v: 10 <= len(re.sub(r"\D", "", v)) <= 15,
    ),
    PiiRule("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    PiiRule(
        "NAME",
        # Имя по метке: "гость: Иван Петров", "firstname: John", "ФИО - Анна Смирнова"
        re.compile(
            r"(?i)(?:гост[ья]|клиент[а]?|фио|имя|фамилия|"
            r"ответственн[а-яё]*(?:\s+за\s+[а-яё]+)?|"
            r"name|firstname|lastname|guest|customer|owner)\s*[:\-=]\s*[\"']?"
            r"((?-i:[A-ZА-ЯЁ][a-zа-яё]+)(?:\s(?-i:[A-ZА-ЯЁ][a-zа-яё]+)){0,2})"
        ),
        group=1,
    ),
]


@dataclass
class PiiFinding:
    type: str
    placeholder: str
    line: int
    value_hash: str  # sha256[:10] - чтобы сверять без хранения значения


@dataclass
class PiiReport:
    found: bool = False
    total: int = 0
    by_type: dict[str, int] = field(default_factory=dict)
    findings: list[PiiFinding] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def mask(text: str) -> tuple[str, PiiReport]:
    """Возвращает (замаскированный текст, отчет)"""
    report = PiiReport()
    mapping: dict[tuple[str, str], str] = {}
    counters: dict[str, int] = {}

    for rule in RULES:

        def replace(match: re.Match[str], rule: PiiRule = rule, src: str = text) -> str:
            value = match.group(rule.group)
            if value.startswith("<") and value.endswith(">"):
                return match.group(0)  # уже замаскировано
            if rule.validator and not rule.validator(value):
                return match.group(0)
            key = (rule.type, value)
            if key not in mapping:
                counters[rule.type] = counters.get(rule.type, 0) + 1
                mapping[key] = f"<{rule.type}_{counters[rule.type]}>"
            placeholder = mapping[key]
            line = src.count("\n", 0, match.start()) + 1
            report.findings.append(
                PiiFinding(
                    type=rule.type,
                    placeholder=placeholder,
                    line=line,
                    value_hash=hashlib.sha256(value.encode()).hexdigest()[:10],
                )
            )
            whole = match.group(0)
            if rule.group == 0:
                return placeholder
            start = match.start(rule.group) - match.start()
            return whole[:start] + placeholder + whole[start + len(value) :]

        text = rule.pattern.sub(replace, text)

    report.total = len(report.findings)
    report.found = report.total > 0
    for f in report.findings:
        report.by_type[f.type] = report.by_type.get(f.type, 0) + 1
    return text, report
