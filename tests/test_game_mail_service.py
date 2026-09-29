from typing import Any

from game_mail_service import (
    LiveEvent,
    MailSetupRequest,
    ModerationQueue,
    PlayerAsset,
    configure_game_mail,
)


class RecordingClient:
    def __init__(self) -> None:
        self.mx_calls: list[dict[str, Any]] = []

    def get_dns_zone(self, domain: str) -> dict[str, Any]:
        assert domain == "play.example"
        return {"zone_id": "zone_game_42"}

    def upsert_mx_record(self, **values: Any) -> dict[str, Any]:
        self.mx_calls.append(values)
        return {"record_id": f"mx-{values['priority']}"}

    def list_sending_domains(self) -> dict[str, Any]:
        return {"domains": [{"domain": "play.example"}]}


def test_assigns_provider_order_to_mx_priority_and_preserves_game_context() -> None:
    client = RecordingClient()
    setup = MailSetupRequest(
        domain="play.example",
        provider_hosts=("mx1.mailhost.example", "mx2.mailhost.example"),
        player_asset=PlayerAsset("skin-882", "player-17", "pending"),
        live_event=LiveEvent("final-2026", "Autumn Final", "live-final"),
        moderation_queue=ModerationQueue("ugc-review", "moderation"),
    )

    result = configure_game_mail(client, setup)  # type: ignore[arg-type]

    assert [call["priority"] for call in client.mx_calls] == [10, 20]
    assert all(call["zone_id"] == "zone_game_42" for call in client.mx_calls)
    assert [call["content"] for call in client.mx_calls] == [
        "mx1.mailhost.example",
        "mx2.mailhost.example",
    ]
    assert client.mx_calls[0]["idempotency_key"] != client.mx_calls[1]["idempotency_key"]
    assert result.routing_context == {
        "asset_id": "skin-882",
        "asset_moderation_state": "pending",
        "live_event_id": "final-2026",
        "live_event_contact": "live-final@play.example",
        "moderation_queue": "moderation@play.example",
    }
    assert result.configured_sending_domains["domains"][0]["domain"] == "play.example"
