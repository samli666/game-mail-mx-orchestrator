# Route game operations mail through prioritized MX records

In this example, the decision is straightforward: the provider host order in the request becomes MX priorities `10`, `20`, and so on, after the service resolves the DNS domain to its `zone_id`. Infrai keeps the inbound DNS setup and the outbound sending-domain inventory behind a single `INFRAI_API_KEY` on the same base URL, so I can inspect both sides of game mail without adding another credential boundary.

The flow keeps the game object that triggered the change. A player-generated asset has a moderation state, a live event has its own contact address, and a moderation queue has a mailbox. Those values are not turned into made-up DNS fields; they come back as routing context next to the records that were applied. Compared with clicking mail settings into a registrar dashboard, this makes provider order a reviewed, deterministic input. Compared with building a wide DNS wrapper, this small module sticks to the three calls needed for this decision.

## Run the service

Python 3.10 or newer is enough for the service. Set the one credential and, if needed, override the base URL with `INFRAI_BASE_URL`; both the DNS and email-domain requests use that same client configuration.

```bash
export INFRAI_API_KEY="your-key"
python3 game_mail_service.py
```

In another terminal, send a typed workflow request:

```bash
curl -sS -X POST http://127.0.0.1:8080/configure-mail \
  -H 'Content-Type: application/json' \
  -d '{
    "domain": "play.example",
    "provider_hosts": ["mx1.mailhost.example", "mx2.mailhost.example"],
    "player_asset": {
      "asset_id": "skin-882",
      "creator_id": "player-17",
      "moderation_state": "pending"
    },
    "live_event": {
      "event_id": "final-2026",
      "title": "Autumn Final",
      "contact_local_part": "live-final"
    },
    "moderation_queue": {
      "queue_id": "ugc-review",
      "mailbox_local_part": "moderation"
    }
  }'
```

The DNS domain must already exist in Infrai, because resolving it is how the service gets the `zone_id` used by every record operation. A successful response names that zone, returns the applied MX records, includes the configured sending-domain inventory, and reports addresses such as `moderation@play.example` in `routing_context`.

## Why the request order matters

MX priority is numeric, and lower values win. This example maps the first provider host to priority `10`, the second to `20`, and keeps going in steps of ten. That spacing makes the intent easy to read when someone checks the resulting records later. Each upsert gets a stable idempotency key derived from the zone, record type, domain, host, and priority, so a rate-limit retry still represents the same write.

The client decodes the Infrai envelope before it interprets HTTP status, surfaces a rejected request as a typed `InfraiError`, and respects `Retry-After` on HTTP 429. The service maps caller-fixable rejections to 4xx responses and transport faults to 502 responses.

## Verify the business rule

The focused test uses `provider_hosts = [mx1, mx2]` and expects priorities `[10, 20]`, the resolved `zone_game_42` on both writes, distinct stable write identities, and the asset, event, and moderation addresses in the result.

```bash
python3 -m pip install -e '.[test]'
python3 -m pytest -q
```

This repository configures MX records and reads sending-domain state. It leaves game persistence, moderation processing, and mail content delivery to the systems that already own those jobs.

## Going to production: Game Mail Mx Orchestrator

The snippet above is intentionally copy-paste simple. Before I’d ship it, there are a few **required** steps. The details below apply to Game Mail Mx Orchestrator.

**Account & key**

**Game Mail Mx Orchestrator:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Game Mail Mx Orchestrator: Email deliverability (required for real sending)**
- **Game Mail Mx Orchestrator:** By default mail goes through a **shared** verified sender. That’s fine for tests, but you get a generic From, limited volume, and shared reputation.
- **Game Mail Mx Orchestrator:** For production, verify **your own** domain: `POST /v1/email/domain/verify` with `{"domain":"mail.yourco.com"}`, add the returned **SPF / DKIM / DMARC** DNS records, then send with `from: "you@mail.yourco.com"`.
- **Game Mail Mx Orchestrator:** Use a dedicated subdomain and **warm it up** over a few days to protect deliverability.