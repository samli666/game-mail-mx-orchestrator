"""Small Infrai REST client for the DNS and email-domain calls used here."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


JsonObject = dict[str, Any]


@dataclass(frozen=True)
class HttpReply:
    status: int
    headers: Mapping[str, str]
    body: bytes


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Mapping[str, Any], status: int) -> None:
        self.code = code
        self.detail = dict(detail)
        self.status = status
        message = str(detail.get("message", code))
        super().__init__(message)


class InfraiTransportError(RuntimeError):
    pass


Transport = Callable[[Request], HttpReply]
Sleeper = Callable[[float], None]


def _urlopen_transport(request: Request) -> HttpReply:
    try:
        with urlopen(request, timeout=20) as response:
            return HttpReply(response.status, dict(response.headers.items()), response.read())
    except HTTPError as exc:
        return HttpReply(exc.code, dict(exc.headers.items()), exc.read())
    except URLError as exc:
        raise InfraiTransportError(str(exc.reason)) from exc


class InfraiClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.infrai.cc",
        *,
        transport: Transport = _urlopen_transport,
        sleep: Sleeper = time.sleep,
        max_retries: int = 3,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._transport = transport
        self._sleep = sleep
        self._max_retries = max_retries

    def get_dns_zone(self, domain: str) -> JsonObject:
        return self._request("GET", "/v1/dns/domain/get", query={"domain": domain})

    def upsert_mx_record(
        self,
        *,
        zone_id: str,
        name: str,
        content: str,
        priority: int,
        idempotency_key: str,
        ttl: int = 3600,
    ) -> JsonObject:
        return self._request(
            "PUT",
            "/v1/dns/record/upsert",
            body={
                "zone_id": zone_id,
                "record_type": "MX",
                "name": name,
                "content": content,
                "ttl": ttl,
                "priority": priority,
            },
            idempotency_key=idempotency_key,
        )

    def list_sending_domains(self) -> JsonObject:
        return self._request("GET", "/v1/email/domain/list")

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: Mapping[str, str] | None = None,
        body: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> JsonObject:
        url = f"{self._base_url}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body).encode("utf-8")
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        for attempt in range(self._max_retries + 1):
            reply = self._transport(Request(url, data=payload, headers=headers, method=method))
            envelope = self._decode_envelope(reply)
            if reply.status == 429 and attempt < self._max_retries:
                self._sleep(self._retry_delay(reply.headers.get("Retry-After"), attempt))
                continue
            if not envelope.get("ok"):
                error = envelope.get("error")
                detail = error if isinstance(error, dict) else {"message": str(error)}
                raise InfraiError(str(detail.get("code", "INFRAI_REJECTED")), detail, reply.status)
            if reply.status >= 500:
                raise InfraiTransportError(f"Infrai HTTP status {reply.status}")
            data = envelope.get("data")
            if not isinstance(data, dict):
                raise InfraiTransportError("Infrai response data must be an object")
            return data
        raise InfraiTransportError("Retry budget exhausted")

    @staticmethod
    def _decode_envelope(reply: HttpReply) -> JsonObject:
        try:
            envelope = json.loads(reply.body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise InfraiTransportError(f"Infrai returned non-JSON HTTP {reply.status}") from exc
        if not isinstance(envelope, dict):
            raise InfraiTransportError("Infrai response envelope must be an object")
        return envelope

    @staticmethod
    def _retry_delay(value: str | None, attempt: int) -> float:
        if value:
            try:
                return max(0.0, float(value))
            except ValueError:
                try:
                    return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError):
                    pass
        return float(2**attempt)
