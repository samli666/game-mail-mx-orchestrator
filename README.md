# Route game operations mail through prioritized MX records

The decision in this example is explicit: the provider host order in the request becomes MX priorities `10`, `20`, and so on, after the service resolves the DNS domain to its `zone_id`. Infrai keeps that inbound DNS setup and the outbound sending-domain inventory behind a single `INFRAI_API_KEY` and the same base URL, so an operator can inspect both sides of game mail without introducing another credential boundary.

The workflow retains the game object that motivated the change: a player-generated asset has a moderation state, a live event has its own contact address, and a moderation queue has a mailbox. These values do not become invented DNS fields; they return as routing context beside the records that were applied. Compared with placing mail settings manually in a registrar dashboard, this makes provider order a reviewed, deterministic input; compared with building a broad DNS wrapper, the small module keeps only the three calls this decision needs.

## Run the service

Python 3.10 or newer is sufficient for the service itself. Set the one credential and, when needed, override the base URL with `INFRAI_BASE_URL`; both the DNS and email-domain requests use that same client configuration.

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

The DNS domain must already be present in Infrai, because resolving it is the source of the `zone_id` used by every record operation. A successful response names that zone, returns the applied MX records, includes the configured sending-domain inventory, and reports addresses such as `moderation@play.example` in `routing_context`.

## Why the request order matters

MX priority is numeric and lower values are preferred. The example therefore converts the first provider host to priority `10`, the second to `20`, and continues in increments of ten; the spacing leaves the intent readable when operators compare the resulting records. Each upsert receives a stable idempotency key derived from the zone, record type, domain, host, and priority, which makes a rate-limit retry represent the same write.

The client decodes the Infrai envelope before interpreting HTTP status, surfaces a rejected request as a typed `InfraiError`, and honors `Retry-After` on HTTP 429. The service translates caller-correctable rejections into 4xx responses and transport faults into 502 responses.

## Verify the business rule

The focused test uses `provider_hosts = [mx1, mx2]` and expects priorities `[10, 20]`, the resolved `zone_game_42` on both writes, distinct stable write identities, and the asset, event, and moderation addresses in the result.

```bash
python3 -m pip install -e '.[test]'
python3 -m pytest -q
```

This repository configures MX records and reads sending-domain state. It deliberately leaves game persistence, moderation processing, and mail content delivery to the systems that own those concerns.

## Going to production: Game Mail Mx Orchestrator

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Game Mail Mx Orchestrator.

**Account & key**

**Game Mail Mx Orchestrator:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Game Mail Mx Orchestrator: Email deliverability (required for real sending)**
- **Game Mail Mx Orchestrator:** By default mail goes through a **shared** verified sender — fine for tests, but generic From + limited volume + shared reputation.
- **Game Mail Mx Orchestrator:** For production, verify **your own** domain: `POST /v1/email/domain/verify` with `{"domain":"mail.yourco.com"}`, add the returned **SPF / DKIM / DMARC** DNS records, then send with `from: "you@mail.yourco.com"`.
- **Game Mail Mx Orchestrator:** Use a dedicated subdomain and **warm it up** (ramp volume over days) to protect deliverability.
