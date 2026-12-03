PY ?= python

.PHONY: install all testcases tests unit lint report runs clean

install:
	$(PY) -m pip install -r requirements.txt

all:            ## полный цикл пайплайна
	$(PY) run_pipeline.py

testcases:      ## только PII -> сценарии -> JSON тест-кейсы
	$(PY) run_pipeline.py --intent testcases

tests:          ## прогон уже сгенерированных тестов + анализ
	$(PY) run_pipeline.py --intent tests_only

unit:           ## юнит-тесты самого пайплайна (PII, парсинг JSON)
	$(PY) -m pytest tests/unit -q

lint:           ## линтинг кода пайплайна
	$(PY) -m ruff check pipeline tests/api_client.py tests/conftest.py tests/unit run_pipeline.py
	$(PY) -m mypy pipeline run_pipeline.py

report:         ## открыть Allure-отчет
	allure open artifacts/latest/allure-report

runs:           ## список прогонов
	@ls -1 artifacts/runs

clean:
	rm -rf artifacts/runs artifacts/latest artifacts/latest_run.txt tests/generated/test_*.py
