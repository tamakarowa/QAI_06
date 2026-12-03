"""Общие фикстуры для сгенерированных автотестов"""

from __future__ import annotations

import os
import sys
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from api_client import BookerClient  # noqa: E402

BASE_URL = os.getenv("API_BASE_URL", "https://restful-booker.herokuapp.com")
# Публичные тестовые учетные данные из документации Restful Booker
ADMIN_USER = os.getenv("BOOKER_USER", "admin")
ADMIN_PASSWORD = os.getenv("BOOKER_PASSWORD", "password123")


@pytest.fixture(scope="session")
def api() -> BookerClient:
    """Клиент API"""
    return BookerClient(BASE_URL)


@pytest.fixture(scope="session")
def admin_credentials() -> dict[str, str]:
    """Валидные учетные данные: {'username': ..., 'password': ...}"""
    return {"username": ADMIN_USER, "password": ADMIN_PASSWORD}


@pytest.fixture(scope="session")
def token(api: BookerClient, admin_credentials: dict[str, str]) -> str:
    """Валидный токен авторизации"""
    resp = api.create_token(**admin_credentials)
    assert resp.status_code == 200, f"Не удалось получить токен: {resp.text}"
    value = resp.json().get("token")
    assert value, f"В ответе нет токена: {resp.text}"
    return str(value)


@pytest.fixture
def booking_payload() -> Callable[..., dict[str, Any]]:
    """Фабрика валидного тела бронирования; любые поля можно переопределить.

    Уникальный lastname позволяет находить именно свое бронирование в фильтрах
    """

    def _make(**overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "firstname": "Test",
            "lastname": f"Auto{uuid.uuid4().hex[:8]}",
            "totalprice": 150,
            "depositpaid": True,
            "bookingdates": {"checkin": "2027-01-10", "checkout": "2027-01-15"},
            "additionalneeds": "Breakfast",
        }
        payload.update(overrides)
        return payload

    return _make


@pytest.fixture
def created_booking(
    api: BookerClient,
    token: str,
    booking_payload: Callable[..., dict[str, Any]],
) -> Iterator[dict[str, Any]]:
    """Созданное бронирование: {'id': int, 'payload': dict}; удаляется после теста"""
    payload = booking_payload()
    resp = api.create_booking(payload)
    assert resp.status_code == 200, f"Не удалось создать бронирование: {resp.text}"
    booking_id = resp.json()["bookingid"]
    yield {"id": booking_id, "payload": payload}
    api.delete_booking(booking_id, token)
