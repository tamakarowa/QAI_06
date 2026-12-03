"""Ручной клиент Restful Booker - единственная точка обращения тестов к API

Сгенерированные автотесты используют только этот клиент, поэтому LLM не нужно
каждый раз заново придумывать HTTP-обвязку, а каждый запрос/ответ попадает
в лог и в Allure
"""

from __future__ import annotations

import json
import logging
from typing import Any

import requests

try:
    import allure
except ImportError:  # клиент работает и без allure
    allure = None  # type: ignore[assignment]

log = logging.getLogger("api")


class BookerClient:
    def __init__(self, base_url: str, timeout: int = 30) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {"Accept": "application/json", "Content-Type": "application/json"}
        )

    # --- низкоуровневый запрос с логированием -------------------------------
    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        raw_body: str | None = None,
    ) -> requests.Response:
        url = f"{self.base_url}{path}"
        resp = self.session.request(
            method,
            url,
            json=json_body if raw_body is None else None,
            data=raw_body,
            params=params,
            headers=headers,
            timeout=self.timeout,
        )
        self._log(resp, json_body if raw_body is None else raw_body)
        return resp

    def _log(self, resp: requests.Response, body: Any) -> None:
        req = resp.request
        safe_headers = {
            k: ("***" if k.lower() in ("cookie", "authorization") else v)
            for k, v in req.headers.items()
        }
        text = (
            f"{req.method} {req.url}\n"
            f"Request headers: {safe_headers}\n"
            f"Request body: {json.dumps(body, ensure_ascii=False) if body is not None else '-'}\n"
            f"Response: {resp.status_code} ({resp.elapsed.total_seconds():.2f}s)\n"
            f"Response body: {resp.text[:2000]}"
        )
        log.info(text)
        if allure is not None:
            allure.attach(
                text,
                name=f"{req.method} {req.path_url} -> {resp.status_code}",
                attachment_type=allure.attachment_type.TEXT,
            )

    @staticmethod
    def auth_headers(token: str) -> dict[str, str]:
        return {"Cookie": f"token={token}"}

    # --- эндпоинты ----------------------------------------------------------
    def ping(self) -> requests.Response:
        return self.request("GET", "/ping")

    def create_token(self, username: str, password: str) -> requests.Response:
        return self.request("POST", "/auth", json_body={"username": username, "password": password})

    def get_booking_ids(self, **filters: Any) -> requests.Response:
        """Фильтры: firstname, lastname, checkin, checkout (YYYY-MM-DD)"""
        return self.request("GET", "/booking", params=filters or None)

    def get_booking(self, booking_id: int | str) -> requests.Response:
        return self.request("GET", f"/booking/{booking_id}")

    def create_booking(self, payload: Any) -> requests.Response:
        return self.request("POST", "/booking", json_body=payload)

    def update_booking(
        self, booking_id: int | str, payload: Any, token: str | None = None
    ) -> requests.Response:
        headers = self.auth_headers(token) if token else None
        return self.request("PUT", f"/booking/{booking_id}", json_body=payload, headers=headers)

    def partial_update_booking(
        self, booking_id: int | str, payload: Any, token: str | None = None
    ) -> requests.Response:
        headers = self.auth_headers(token) if token else None
        return self.request("PATCH", f"/booking/{booking_id}", json_body=payload, headers=headers)

    def delete_booking(self, booking_id: int | str, token: str | None = None) -> requests.Response:
        headers = self.auth_headers(token) if token else None
        return self.request("DELETE", f"/booking/{booking_id}", headers=headers)
