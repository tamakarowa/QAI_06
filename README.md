# AI QA Pipeline: Restful Booker API

Автоматизированный AI-driven QA-пайплайн для REST API [Restful Booker](https://restful-booker.herokuapp.com/apidoc/index.html).
Принимает бизнес-чек-лист, маскирует персональные данные, с помощью LLM генерирует тестовые сценарии, JSON-тест-кейсы и автотесты, проверяет их линтером и AI code review, запускает, строит Allure-отчет и формирует QA-summary и JSON-баг-репорты

Стек: Python 3.12, pytest, requests, allure-pytest, jsonschema, ruff, mypy, LLM через OpenRouter, GitHub Actions

## Схема пайплайна

```
input/checklist.md
   │
   ▼
[1] pii        ── поиск и маскирование PII ─────────────► 01_masked_checklist.md, 01_pii_report.json
[2] scenarios  ── LLM: чек-лист → тестовые сценарии ───► 02_scenarios.md
[3] testcases  ── LLM: сценарии → JSON + JSON Schema ──► 03_testcases.json
[4] autotests  ── LLM: тест-кейсы → pytest ────────────► tests/generated/test_generated_api.py
[5] lint       ── ruff check / ruff format / mypy ─────► 05_lint_report.md
[6] review     ── LLM: AI code review ──────────────────► 06_code_review.md
[7] run_tests  ── pytest + логи запросов ──────────────► 07_junit.xml, allure-results/, logs/
[8] allure     ── allure generate ─────────────────────► allure-report/
[9] analyze    ── LLM: баг-репорты + QA summary ───────► 08_test_results.json, 09_bug_reports.json, 10_qa_summary.md
```

Все промежуточные и итоговые результаты сохраняются в `artifacts/runs/<дата_время>/`, прогоны не перезаписывают друг друга. `artifacts/latest` - ссылка на последний прогон. В CI артефакты выгружаются как artifact сборки

## Ключевые решения

- **PII до LLM.** Email, телефоны, банковские карты (с проверкой Луна), пароли, токены/ключи, паспорт, СНИЛС, IBAN, IP и имена по меткам заменяются плейсхолдерами `<EMAIL_1>`. Одинаковые значения получают одинаковый плейсхолдер, поэтому смысл чек-листа сохраняется. В отчет попадают только тип, строка и хэш, а не сами значения. Перед отправкой промпт проверяется на PII повторно
- **Валидация ответов LLM.** Тест-кейсы и баг-репорты проверяются по JSON Schema (`schemas/`). Если ответ невалиден, запрос повторяется с текстом ошибок
- **Самопроверка автотестов.** Сгенерированный код проходит `ast` и `ruff`; при ошибках LLM получает их и исправляет код (до 2 повторов)
- **Ручной API-клиент.** `tests/api_client.py` и фикстуры `tests/conftest.py` написаны вручную, LLM генерирует только тесты поверх них. Это делает автотесты стабильнее, а каждый запрос/ответ попадает в лог и Allure-вложения (токены и cookie маскируются)
- **Ожидания = бизнес-требования.** Ожидаемые статус-коды берутся из чек-листа, а не подгоняются под фактическое поведение сервиса, поэтому известные дефекты Restful Booker (например 500 вместо 400 при невалидном теле, 201 вместо 200 у `DELETE`) превращаются в баг-репорты
- **Классификация падений.** Каждый баг помечается как `product_bug`, `test_bug` или `environment_issue`
- **LLM-профили по этапам.** У каждого этапа своя temperature и max_tokens (`pipeline/config.py`)
- **История прогонов.** Каждый прогон в своей папке, Allure показывает тренды
- **Упавшие тесты не ломают пайплайн.** Он доходит до анализа и баг-репортов; код выхода 1 только при сбое самого этапа

## Структура

```
.github/workflows/pipeline.yml  CI: unit + lint, затем полный пайплайн, upload-artifact
input/checklist.md              бизнес-чек-лист (содержит PII для проверки маскирования)
pipeline/
  config.py                     пути, переменные окружения, LLM-профили
  llm_client.py                 клиент OpenRouter, загрузка промптов, разбор и валидация JSON
  pii_masker.py                 поиск и маскирование PII
  stages.py                     реализация этапов 1-9
  prompts/                      промпты по этапам (01_ ... 06_)
schemas/                        JSON Schema тест-кейсов и баг-репортов
tests/
  api_client.py                 клиент Restful Booker с логированием в Allure
  conftest.py                   фикстуры: api, token, booking_payload, created_booking
  generated/                    сгенерированные автотесты
  unit/                         юнит-тесты пайплайна (PII, разбор ответов LLM)
run_pipeline.py                 оркестратор
```

## Запуск локально

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # вписать OPENROUTER_API_KEY

python run_pipeline.py             # полный цикл (или make all)
```

Для HTML-отчета нужен [Allure CLI](https://allurereport.org/docs/install/) (`brew install allure` / `scoop install allure`), без него сохраняются только `allure-results`. Просмотр: `allure serve artifacts/allure-results`

### Маршруты и отдельные этапы

```bash
python run_pipeline.py --intent testcases    # PII -> сценарии -> тест-кейсы, без автотестов
python run_pipeline.py --intent pii          # только проверка и маскирование PII
python run_pipeline.py --intent tests_only   # прогон уже сгенерированных тестов + анализ
python run_pipeline.py --only lint review    # отдельные этапы
python run_pipeline.py --from run_tests      # продолжить с этапа (в последнем прогоне)
python run_pipeline.py --only analyze --run 2026-12-03_14-44-59  # этап в конкретном прогоне
make runs                                    # список прогонов
make report                                  # открыть Allure последнего прогона
make unit                                    # юнит-тесты пайплайна
```

## Запуск в GitHub Actions

1. Settings → Secrets and variables → Actions → **New repository secret**: `OPENROUTER_API_KEY`
2. (опционально) Variables → `LLM_MODEL`
3. Actions → **AI QA Pipeline** → Run workflow (можно выбрать intent) или push в `main`
4. Результаты: вкладка Summary (QA summary) и архив `qa-pipeline-artifacts-N`

## Артефакты

Полный прогон и `--intent` создают новую папку `artifacts/runs/<дата_время>/`; `--only` и `--from` дописывают в последний прогон (или в указанный через `--run`). Перед генерацией Allure-отчета подтягивается `history` предыдущего прогона, поэтому в отчете виден тренд по прогонам


| Файл | Что внутри |
|---|---|
| `00_run_info.json` | модель, статус и длительность каждого этапа |
| `01_masked_checklist.md` | чек-лист после маскирования |
| `01_pii_report.json` | найденные PII: тип, строка, хэш |
| `02_scenarios.md` | тестовые сценарии |
| `03_testcases.json` | JSON-тест-кейсы, валидные по схеме |
| `04_generated_tests/` | копия сгенерированных автотестов |
| `05_lint_report.md` | результаты ruff и mypy |
| `06_code_review.md` | AI code review |
| `07_junit.xml`, `allure-results/`, `allure-report/` | результаты прогона |
| `logs/` | лог пайплайна, лог pytest с запросами и ответами |
| `08_test_results.json` | статистика прогона |
| `09_bug_reports.json` | JSON-баг-репорты |
| `10_qa_summary.md` | итоговый QA-отчет |

## Ограничения и ручная проверка

LLM на каждом этапе недетерминирована: два прогона на одном чек-листе дают разные тест-кейсы, разные автотесты и, как следствие, разные падения. Пайплайн снижает риск ошибок (JSON Schema, ruff, повторы с текстом ошибки, детерминированные правила для severity и priority), но не убирает его полностью. Поэтому баг-репорты из `09_bug_reports.json` - это кандидаты в дефекты, которые QA подтверждает перед заведением в трекер

### Что LLM делает неточно

- **Классификация падений.** Ошибку в сгенерированном тесте LLM иногда принимает за дефект продукта
- **Ожидаемые коды ответа.** Если код ошибки не указан в чек-листе, LLM выбирает его сама (например 403 на неверный пароль). Такие места помечаются в тест-кейсе как "Допущение", но не всегда
- **Формулировки в summary.** LLM может преувеличивать ("критические дефекты" при отсутствии critical) или повторять общие слова о качестве тестов

### Пример: ложный дефект, пойманный по логам

В одном из прогонов пайплайн завел `BUG-006: PUT /booking/{id} не обновляет additionalneeds` как product_bug. Проверка по логу запросов:

```bash
grep -A3 "PUT https" artifacts/latest/logs/pytest.log
```

```
PUT https://restful-booker.herokuapp.com/booking/3321
Request body: {"firstname": "Jane", "lastname": "Doe", "totalprice": 200, "depositpaid": false, "bookingdates": {...}}
Response: 200
```

В теле запроса нет `additionalneeds`, поэтому сервер оставил прежнее значение. Пункт чек-листа "PUT меняет все поля" тест не проверял корректно - это **test_bug**. При этом разбор выявил реальное наблюдение по продукту: сервис молча принимает неполное тело PUT, хотя по REST-семантике PUT - это полная замена ресурса (minor)

### Как проверять баг-репорт

1. Открыть `artifacts/latest/logs/pytest.log` или вложения шага в Allure - там каждый запрос и ответ (токены скрыты)
2. Сверить `Request body` с целью теста: действительно ли отправлены невалидные данные или нужный набор полей
3. Сверить `Response body` с ожиданием: не вернул ли сервер данные ресурса, который тест считал несуществующим
4. Посмотреть код теста в `04_generated_tests/test_generated_api.py`
5. Подтвержденные дефекты продукта заводить в трекер, ошибки тестов - исправлять промпты (`pipeline/prompts/03_autotests.md`)

### Подтвержденные дефекты Restful Booker

Стабильно воспроизводятся от прогона к прогону:

| Дефект | Ожидание | Факт |
|---|---|---|
| POST /auth с неверным паролем | код ошибки 4xx | 200 и `{"reason": "Bad credentials"}` |
| POST /booking без firstname | 400 | 500 Internal Server Error |
| POST /booking с checkout раньше checkin | 400 | 200, бронирование создано |
| POST /booking с totalprice строкой | 400 | 200, totalprice сохранен как null |
| PUT /booking/{id} с неполным телом | 400 или очистка поля | 200, старое значение сохранено |
