from typing import Any

import allure


@allure.id("TC-001")
@allure.title("Проверка healthcheck")
@allure.feature("Healthcheck")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_001_healthcheck(api: Any):
    with allure.step("Выполнить GET запрос на /ping"):
        resp = api.ping()
    assert resp.status_code == 201, f"Ожидали 201, получили {resp.status_code}: {resp.text}"


@allure.id("TC-002")
@allure.title("Получение токена с валидными учетными данными")
@allure.feature("Auth")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_002_get_token_with_valid_credentials(api: Any, admin_credentials: dict):
    with allure.step("Выполнить POST запрос на /auth с валидными username и password"):
        resp = api.create_token(**admin_credentials)
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    assert "token" in resp.json(), f"Токен отсутствует в ответе: {resp.text}"


@allure.id("TC-003")
@allure.title("Получение ошибки при неверном пароле")
@allure.feature("Auth")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_003_get_token_with_invalid_password(api: Any):
    with allure.step("Выполнить POST запрос на /auth с валидным username и неверным password"):
        resp = api.create_token(username="testuser", password="wrongpassword")
    assert resp.status_code == 403, f"Ожидали 403, получили {resp.status_code}: {resp.text}"


@allure.id("TC-004")
@allure.title("Создание бронирования с валидными данными")
@allure.feature("Create booking")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_004_create_booking_with_valid_data(api: Any, booking_payload: Any):
    payload = booking_payload(
        firstname="John",
        lastname="Doe",
        totalprice=100,
        depositpaid=True,
        bookingdates={"checkin": "2023-01-01", "checkout": "2023-01-10"},
    )
    with allure.step("Выполнить POST запрос на /booking с валидными данными"):
        resp = api.create_booking(payload)
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    response_data = resp.json()
    assert "bookingid" in response_data, f"Нет bookingid в ответе: {response_data}"
    assert response_data["booking"] == payload, f"Данные не совпадают: {response_data}"


@allure.id("TC-005")
@allure.title("Создание бронирования без обязательного поля firstname")
@allure.feature("Create booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_005_create_booking_without_required_field(api: Any, booking_payload: Any):
    payload = booking_payload()
    payload.pop("firstname")
    with allure.step("Выполнить POST запрос на /booking без поля firstname"):
        resp = api.create_booking(payload)
    assert resp.status_code == 400, f"Ожидали 400, получили {resp.status_code}: {resp.text}"


@allure.id("TC-006")
@allure.title("Создание бронирования с датой выезда раньше даты заезда")
@allure.feature("Create booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_006_create_booking_with_invalid_dates(api: Any, booking_payload: Any):
    payload = booking_payload(bookingdates={"checkin": "2023-01-10", "checkout": "2023-01-01"})
    with allure.step("Выполнить POST запрос на /booking с невалидными датами"):
        resp = api.create_booking(payload)
    assert resp.status_code == 400, f"Ожидали 400, получили {resp.status_code}: {resp.text}"


@allure.id("TC-007")
@allure.title("Создание бронирования с некорректным типом totalprice")
@allure.feature("Create booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_007_create_booking_with_invalid_price_type(api: Any, booking_payload: Any):
    payload = booking_payload(totalprice="invalid")
    with allure.step("Выполнить POST запрос на /booking с невалидным totalprice"):
        resp = api.create_booking(payload)
    assert resp.status_code == 400, f"Ожидали 400, получили {resp.status_code}: {resp.text}"


@allure.id("TC-008")
@allure.title("Получение созданного бронирования по id")
@allure.feature("Get booking")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_008_get_booking_by_id(api: Any, created_booking: dict):
    booking_id = created_booking["id"]
    expected_payload = created_booking["payload"]
    with allure.step(f"Выполнить GET запрос на /booking/{booking_id}"):
        resp = api.get_booking(booking_id)
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    assert resp.json() == expected_payload, f"Данные не совпадают: {resp.json()}"


@allure.id("TC-009")
@allure.title("Фильтрация бронирований по firstname и lastname")
@allure.feature("Get booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_009_filter_bookings_by_name(api: Any, created_booking: dict):
    payload = created_booking["payload"]
    with allure.step("Выполнить GET запрос с параметрами firstname и lastname"):
        resp = api.get_booking_ids(firstname=payload["firstname"], lastname=payload["lastname"])
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    bookings = resp.json()
    assert any(b["bookingid"] == created_booking["id"] for b in bookings), "Бронирование не найдено"


@allure.id("TC-010")
@allure.title("Получение несуществующего бронирования")
@allure.feature("Get booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_010_get_nonexistent_booking(api: Any, created_booking: dict):
    booking_id = created_booking["id"]
    with allure.step(f"Удалить бронирование {booking_id}"):
        api.delete_booking(booking_id, token=None)
    with allure.step(f"Выполнить GET запрос на /booking/{booking_id}"):
        resp = api.get_booking(booking_id)
    assert resp.status_code == 404, f"Ожидали 404, получили {resp.status_code}: {resp.text}"


@allure.id("TC-011")
@allure.title("Полное обновление бронирования с валидным токеном")
@allure.feature("Update booking")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_011_full_update_booking_with_token(api: Any, created_booking: dict, token: str):
    booking_id = created_booking["id"]
    new_data = {
        "firstname": "Jane",
        "lastname": "Doe",
        "totalprice": 200,
        "depositpaid": False,
        "bookingdates": {"checkin": "2023-02-01", "checkout": "2023-02-10"},
    }
    with allure.step(f"Выполнить PUT запрос на /booking/{booking_id} с новыми данными"):
        resp = api.update_booking(booking_id, new_data, token)
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    assert resp.json() == new_data, f"Данные не обновились: {resp.json()}"


@allure.id("TC-012")
@allure.title("Частичное обновление бронирования с валидным токеном")
@allure.feature("Update booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_012_partial_update_booking_with_token(api: Any, created_booking: dict, token: str):
    booking_id = created_booking["id"]
    update_data = {"firstname": "Jane"}
    with allure.step(f"Выполнить PATCH запрос на /booking/{booking_id} с частичными данными"):
        resp = api.partial_update_booking(booking_id, update_data, token)
    assert resp.status_code == 200, f"Ожидали 200, получили {resp.status_code}: {resp.text}"
    assert resp.json()["firstname"] == "Jane", "Имя не обновилось"


@allure.id("TC-013")
@allure.title("Обновление бронирования без токена")
@allure.feature("Update booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_013_update_booking_without_token(api: Any, created_booking: dict):
    booking_id = created_booking["id"]
    with allure.step(f"Выполнить PUT запрос на /booking/{booking_id} без токена"):
        resp = api.update_booking(booking_id, {}, token=None)
    assert resp.status_code == 403, f"Ожидали 403, получили {resp.status_code}: {resp.text}"


@allure.id("TC-014")
@allure.title("Удаление бронирования с валидным токеном")
@allure.feature("Delete booking")
@allure.severity(allure.severity_level.CRITICAL)
def test_tc_014_delete_booking_with_token(api: Any, created_booking: dict, token: str):
    booking_id = created_booking["id"]
    with allure.step(f"Выполнить DELETE запрос на /booking/{booking_id} с токеном"):
        resp = api.delete_booking(booking_id, token)
    assert resp.status_code == 201, f"Ожидали 201, получили {resp.status_code}: {resp.text}"
    with allure.step(f"Проверить, что бронирование {booking_id} удалено"):
        resp = api.get_booking(booking_id)
    assert resp.status_code == 404, f"Ожидали 404, получили {resp.status_code}: {resp.text}"


@allure.id("TC-015")
@allure.title("Удаление бронирования без токена")
@allure.feature("Delete booking")
@allure.severity(allure.severity_level.NORMAL)
def test_tc_015_delete_booking_without_token(api: Any, created_booking: dict):
    booking_id = created_booking["id"]
    with allure.step(f"Выполнить DELETE запрос на /booking/{booking_id} без токена"):
        resp = api.delete_booking(booking_id, token=None)
    assert resp.status_code == 403, f"Ожидали 403, получили {resp.status_code}: {resp.text}"
