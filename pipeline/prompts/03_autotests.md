Напиши автотесты на Python (pytest) по JSON тест-кейсам.

Готовая инфраструктура (НЕ переопределяй ее и не импортируй requests):

Фикстуры из conftest.py:
- api: BookerClient - клиент API
- token: str - валидный токен
- admin_credentials: dict - {"username": ..., "password": ...} для валидной авторизации
- booking_payload: Callable[..., dict] - фабрика валидного тела бронирования, поля можно переопределить: booking_payload(firstname="X"). lastname уникальный
- created_booking: dict - уже созданное бронирование {"id": int, "payload": dict}, удаляется после теста

Методы BookerClient (все возвращают requests.Response):
- api.ping()
- api.create_token(username, password)
- api.get_booking_ids(**filters)  # firstname, lastname, checkin, checkout
- api.get_booking(booking_id)
- api.create_booking(payload)
- api.update_booking(booking_id, payload, token)          # без token (или token=None) - запрос без авторизации
- api.partial_update_booking(booking_id, payload, token)  # без token (или token=None) - запрос без авторизации
- api.delete_booking(booking_id, token)                   # без token (или token=None) - запрос без авторизации

Формат ответов API (из документации):
- POST /auth -> {"token": "..."}
- POST /booking -> {"bookingid": int, "booking": {firstname, lastname, totalprice, depositpaid, bookingdates, additionalneeds}} - поля бронирования ВНУТРИ ключа "booking"
- GET /booking/{id}, PUT, PATCH -> {firstname, lastname, totalprice, depositpaid, bookingdates, additionalneeds} - поля в корне
- GET /booking -> [{"bookingid": int}, ...]
- Ответы не всегда JSON (например текст ошибки): перед resp.json() проверяй код ответа, тело в сообщениях assert бери через resp.text

Требования:
- Один тест-кейс = одна функция test_tc_NNN_<короткое_имя_snake_case>
- Перед каждой функцией декораторы:
  @allure.id("TC-NNN")
  @allure.title("<title тест-кейса>")
  @allure.feature("<раздел: Healthcheck / Auth / Create booking / Get booking / Update booking / Delete booking>")
  @allure.severity(allure.severity_level.CRITICAL|NORMAL|MINOR)  # high/medium/low
- Шаги оборачивай в `with allure.step("..."):`
- Ожидаемый статус-код бери из expected_result.status_code - это требование бизнеса, НЕ подгоняй его под известное поведение сервиса
- Каждый assert с понятным сообщением, в котором есть фактический статус и тело ответа: assert resp.status_code == 400, f"Ожидали 400, получили {resp.status_code}: {resp.text}"
- Проверяй не только код, но и тело ответа там, где это есть в ожидаемом результате
- Если тест создает бронирование сам (не через created_booking) - удали его в конце через api.delete_booking(id, token), даже если проверки упали (try/finally)
- Тесты независимы друг от друга, без глобального состояния
- База Restful Booker общая для всех пользователей: НИКОГДА не используй захардкоженные id (999, 1, 12345 и т.п.). Для несуществующего бронирования создай его, удали через api.delete_booking и запроси тот же id
- В негативных тестах невалидное значение передавай явно: payload = booking_payload(totalprice="abc") или удали поле через payload.pop("firstname"). Убедись, что отправляемые данные действительно невалидны по смыслу тест-кейса
- В сообщениях assert негативных тестов выводи и отправленный payload: f"... payload={payload}, ответ {resp.status_code}: {resp.text}"
- Импорты только: import allure, import pytest (если нужен), from typing import Any (если нужен)
- Код должен проходить ruff (pyflakes, pycodestyle, isort), строки до 100 символов, без неиспользуемых импортов и переменных
- Верни только код одного Python-файла в блоке ```python```

JSON ТЕСТ-КЕЙСЫ:
{{TESTCASES}}
