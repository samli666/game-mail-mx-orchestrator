"""Typed game-mail workflow and a small runnable HTTP service."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Mapping

from infrai_mail_dns import InfraiClient, InfraiError, InfraiTransportError


@dataclass(frozen=True)
class PlayerAsset:
    asset_id: str
    creator_id: str
    moderation_state: str


@dataclass(frozen=True)
class LiveEvent:
    event_id: str
    title: str
    contact_local_part: str


@dataclass(frozen=True)
class ModerationQueue:
    queue_id: str
    mailbox_local_part: str


@dataclass(frozen=True)
class MailSetupRequest:
    domain: str
    provider_hosts: tuple[str, ...]
    player_asset: PlayerAsset
    live_event: LiveEvent
    moderation_queue: ModerationQueue

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "MailSetupRequest":
        hosts = value["provider_hosts"]
        if not isinstance(hosts, list) or not hosts:
            raise ValueError("provider_hosts must be a non-empty list")
        return cls(
            domain=str(value["domain"]),
            provider_hosts=tuple(str(host) for host in hosts),
            player_asset=PlayerAsset(**value["player_asset"]),
            live_event=LiveEvent(**value["live_event"]),
            moderation_queue=ModerationQueue(**value["moderation_queue"]),
        )


@dataclass(frozen=True)
class MailSetupResult:
    domain: str
    zone_id: str
    mx_records: tuple[dict[str, Any], ...]
    configured_sending_domains: dict[str, Any]
    routing_context: dict[str, str]


def configure_game_mail(client: InfraiClient, setup: MailSetupRequest) -> MailSetupResult:
    """Resolve the zone, apply ordered MX records, then inspect outbound domains."""
    zone = client.get_dns_zone(setup.domain)
    zone_id = str(zone["zone_id"])
    records: list[dict[str, Any]] = []
    for index, host in enumerate(setup.provider_hosts, start=1):
        priority = index * 10
        identity = f"{zone_id}|MX|{setup.domain}|{host}|{priority}"
        key = "game-mail-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()
        records.append(
            client.upsert_mx_record(
                zone_id=zone_id,
                name=setup.domain,
                content=host,
                priority=priority,
                idempotency_key=key,
            )
        )

    sending_domains = client.list_sending_domains()
    return MailSetupResult(
        domain=setup.domain,
        zone_id=zone_id,
        mx_records=tuple(records),
        configured_sending_domains=sending_domains,
        routing_context={
            "asset_id": setup.player_asset.asset_id,
            "asset_moderation_state": setup.player_asset.moderation_state,
            "live_event_id": setup.live_event.event_id,
            "live_event_contact": f"{setup.live_event.contact_local_part}@{setup.domain}",
            "moderation_queue": f"{setup.moderation_queue.mailbox_local_part}@{setup.domain}",
        },
    )


class GameMailHandler(BaseHTTPRequestHandler):
    client: InfraiClient

    def do_POST(self) -> None:
        if self.path != "/configure-mail":
            self._json(404, {"error": "route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = json.loads(self.rfile.read(length))
            result = configure_game_mail(self.client, MailSetupRequest.from_mapping(raw))
            self._json(200, asdict(result))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except InfraiError as exc:
            status = exc.status if 400 <= exc.status < 500 else 502
            self._json(status, {"error": str(exc), "code": exc.code})
        except InfraiTransportError as exc:
            self._json(502, {"error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:
        return

    def _json(self, status: int, value: Mapping[str, Any]) -> None:
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    api_key = os.environ["INFRAI_API_KEY"]
    base_url = os.environ.get("INFRAI_BASE_URL", "https://api.infrai.cc")
    GameMailHandler.client = InfraiClient(api_key, base_url=base_url)
    port = int(os.environ.get("PORT", "8080"))
    print(f"Game mail service listening on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), GameMailHandler).serve_forever()


if __name__ == "__main__":
    main()
