# Integrations

Every integration runs in **dry-run mode** until its keys are in `.env`. A dry run makes no network call and writes the message or call to the `outbox` table with `dry_run=1`. `DRY_RUN=1` forces dry run for everything. Check the outbox with `GET /api/outbox` (bearer `API_TOKEN`) or in the dashboard.

| Channel | Code | Inbound webhook | Status of the API shape |
| --- | --- | --- | --- |
| Telegram | `proven/channels/telegram.py` | `POST /webhooks/telegram`, or long polling with `python -m proven.channels.telegram_poll` | Telegram Bot API, stable; not re-fetched today |
| WhatsApp (Twilio) | `proven/channels/whatsapp.py` | `POST /webhooks/twilio/whatsapp` | Twilio Messages API and RequestValidator, from the installed `twilio` SDK |
| iMessage (Linq) | `proven/channels/imessage.py` | `POST /webhooks/linq` | **Verified** from Linq docs, 5 Dec 2026 |
| Phone call (ElevenLabs + Twilio) | `proven/channels/voice.py` | `POST /webhooks/elevenlabs/post-call`, `POST /api/voice/tools/*` | **Verified** from ElevenLabs docs, 5 Dec 2026 |
| Phone call fallback (Twilio only) | `proven/channels/voice.py` | `POST /webhooks/twilio/voice-gather` | Twilio Calls API with inline `Twiml`; standard |
| Devin (main agent) | `proven/agent/devin.py`, `devin_prompt.py` | Devin calls `/api/agent/*` | **Verified** from Devin docs, 5 Dec 2026 |

## What was verified, and where

### Devin
**Verified:** [API overview](https://docs.devin.ai/api-reference/overview), [Teams quick start](https://docs.devin.ai/api-reference/getting-started/teams-quickstart.md), [v3 create session](https://docs.devin.ai/api-reference/v3/sessions/post-organizations-sessions.md), [v3 get session](https://docs.devin.ai/api-reference/v3/sessions/get-organizations-session.md), [v3 messages](https://docs.devin.ai/api-reference/v3/sessions/post-organizations-sessions-messages.md) and [v1 legacy](https://docs.devin.ai/api-reference/v1/sessions/retrieve-details-about-an-existing-session.md).
- v3 is current. Requests use `Authorization: Bearer cog_...`, from a service user created under Settings → Devin API → Service users.
- The v3 paths are:
  - `POST https://api.devin.ai/v3/organizations/{org_id}/sessions` with `{prompt, title, tags, structured_output_schema}`.
  - `GET .../sessions/{id}`, which returns `status` (`new|claimed|running|exit|error|suspended|resuming`), `status_detail` (`working|waiting_for_user|finished|...`) and `structured_output`.
  - `POST .../sessions/{id}/messages` with `{message}`.
  - `GET .../sessions/{id}/messages`, which returns `{items: [{source: devin|user, message}]}`.
- Legacy v1 is used when `DEVIN_ORG_ID` is blank. Its paths are `POST /v1/sessions`, `GET /v1/sessions/{id}` (which returns `status_enum`) and `POST /v1/sessions/{id}/message`.
- **Assumed:** a session counts as finished when `status` is `exit`, `error` or `suspended`, or when `status_detail` is `finished`, `waiting_for_user` or any limit or error value. With v1 it counts as finished when `status_enum` is `finished`, `blocked`, `expired` or a suspend value.

### ElevenLabs
**Verified:** [Twilio outbound call](https://elevenlabs.io/docs/eleven-agents/api-reference/integrations/twilio/outbound-call.md), [post-call webhooks](https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks.md), [create tool](https://elevenlabs.io/docs/eleven-agents/api-reference/tools/create.md), [create agent](https://elevenlabs.io/docs/eleven-agents/api-reference/agents/create.md) and [update agent](https://elevenlabs.io/docs/eleven-agents/api-reference/agents/update.md).
- **Outbound call:** `POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call` with `{agent_id, agent_phone_number_id, to_number, conversation_initiation_client_data: {dynamic_variables}}`. It returns `{success, message, conversation_id, callSid}`.
- **Post-call webhook:** events of type `post_call_transcription` carry `data.transcript[] {role, message}`, `data.analysis.data_collection_results` and `data.conversation_initiation_client_data.dynamic_variables`. Requests are signed with the `ElevenLabs-Signature` header.
- **Tools:** `POST /v1/convai/tools` with `{tool_config: {type: "webhook", name, description, api_schema: {url, method, request_headers, request_body_schema}}}`.
- **Agents:** `POST /v1/convai/agents/create` and `PATCH /v1/convai/agents/{id}`. The prompt lives at `conversation_config.agent.prompt.{prompt, tool_ids}`, the data collection fields at `platform_settings.data_collection` and the webhook at `platform_settings.workspace_overrides.webhooks.post_call_webhook_id`.
- **Assumed:**
  - The signature header format is `t=<unix>,v0=<hex HMAC-SHA256(secret, "<t>.<raw body>")>`. That's what the official SDK's `construct_event` checks; the page only says to use the SDK.
  - Each `data_collection_results[field]` is an object with a `value` key. The code also accepts plain values.
  - The `POST /v1/workspace/webhooks` body `{settings: {auth_type: "hmac", name, webhook_url}}` comes from the SDK example, and its response field names are a guess. The setup script prints the raw response.

### Linq (iMessage)
**Verified:** [quick start](https://docs.linqapp.com/channel/imessage/getting-started/quickstart/index.md), [webhooks](https://docs.linqapp.com/channel/imessage/guides/webhooks/index.md) and [webhook events](https://docs.linqapp.com/channel/imessage/guides/webhooks/events/index.md).
- **Base URL:** `https://api.linqapp.com/api/partner/v3`, with `Authorization: Bearer <token>`. Linq issues the token to partners.
- **Send:** `POST /messages` with `{"to": ["+44..."], "message": {"parts": [{"type": "text", "value": "..."}]}}`. We send no `from`, as Linq recommends. The response is `{chat_id, from, message: {id, parts}}`.
- **Inbound:** subscribe to `message.received` at `POST /webhook-subscriptions` with `{target_url, subscribed_events}`. The envelope is `{event_type, event_id, webhook_version, data: {chat, direction, sender_handle: {handle}, parts: [...]}}`; in 2025-01-01 payloads these fields are nested under `data.message`.
- **Signature (Standard Webhooks):** headers `webhook-id`, `webhook-timestamp` and `webhook-signature: v1,<base64>`. The HMAC-SHA256 is computed over `"{id}.{timestamp}.{raw body}"` with the base64-decoded secret, after stripping `whsec_`, and the timestamp must be within 5 minutes.

### Twilio WhatsApp
- **Send:** `POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json` as a form with `From=whatsapp:+…`, `To=whatsapp:+…`, `Body` and optional `MediaUrl` (public URLs only), using HTTP Basic auth `AccountSid:AuthToken`. The body limit is 1600 characters.
- **Inbound:** a form post with `From`, `Body`, `NumMedia` and `MediaUrl{n}`. `X-Twilio-Signature` is checked with `twilio.request_validator.RequestValidator` against `PUBLIC_BASE_URL + path`, so `PUBLIC_BASE_URL` must be exactly the URL configured in Twilio.

### Telegram
- **Methods used:** `sendMessage` with `reply_markup.inline_keyboard` (callback buttons, and URL buttons only for public http(s) URLs, because Telegram rejects localhost ones), `sendDocument` (multipart), `answerCallbackQuery`, `getFile` plus a download from `https://api.telegram.org/file/bot<token>/<file_path>`, `setWebhook` with `secret_token` (checked in the `X-Telegram-Bot-Api-Secret-Token` header), `deleteWebhook`, `getUpdates` and `getMe`.
- **Linking a chat to a user:** the user opens `t.me/<bot>?start=<connect_code>`, and the bot receives `/start <connect_code>` and sets `users.telegram_chat_id`.

## Going live

Add the keys to `.env`; a blank value keeps that channel in dry run.

```
PUBLIC_BASE_URL=https://<your-ngrok-subdomain>.ngrok-free.app   # must be the exact public https URL
API_TOKEN=<long random string>                                   # Devin + ElevenLabs tools + dashboard

TELEGRAM_BOT_TOKEN=<from @BotFather>
TELEGRAM_WEBHOOK_SECRET=<random, letters/digits/_-, up to 256 chars>
TELEGRAM_BOT_USERNAME=<bot username, for t.me links>

TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886      # sandbox number, or your approved sender
TWILIO_VOICE_FROM=+44...                         # only for the Twilio-only call fallback

ELEVENLABS_API_KEY=...
ELEVENLABS_AGENT_ID=<printed by scripts/setup_elevenlabs_agent.py>
ELEVENLABS_PHONE_NUMBER_ID=<Twilio number imported into ElevenLabs>
ELEVENLABS_VOICE_ID=<optional British voice>
ELEVENLABS_WEBHOOK_SECRET=<HMAC secret of the post-call webhook>
ELEVENLABS_POST_CALL_WEBHOOK_ID=<optional, to attach the webhook to the agent>

LINQ_API_KEY=<partner token from Linq>
LINQ_BASE_URL=                                   # blank = https://api.linqapp.com/api/partner/v3
LINQ_FROM_NUMBER=                                # blank = let Linq pick the line (recommended)
LINQ_WEBHOOK_SECRET=whsec_...

DEVIN_API_KEY=cog_...                            # service user key (v3); apk_... for legacy v1
DEVIN_ORG_ID=org-...                             # set it to use v3; blank = legacy v1
DEVIN_API_BASE=                                  # blank = default for the version
DEVIN_POLL_SECONDS=15
```

## Setup commands

```bash
# 1. public URL (Devin, ElevenLabs, Twilio and Linq must reach the server)
ngrok http 8000                       # put the https URL in PUBLIC_BASE_URL, then restart the server
.venv/bin/uvicorn proven.app:app --port 8000

# 2. Telegram: webhook, or long polling with no public URL (safest for local tests)
.venv/bin/python scripts/setup_telegram_webhook.py
.venv/bin/python -m proven.channels.telegram_poll      # alternative: poll instead of webhook

# 3. WhatsApp: in the Twilio console (Messaging -> WhatsApp sandbox -> "When a message comes in")
#    set  POST {PUBLIC_BASE_URL}/webhooks/twilio/whatsapp ; join the sandbox from your phone.

# 4. iMessage: subscribe Linq to inbound messages
curl -X POST https://api.linqapp.com/api/partner/v3/webhook-subscriptions \
  -H "Authorization: Bearer $LINQ_API_KEY" -H "Content-Type: application/json" \
  -d '{"target_url": "'$PUBLIC_BASE_URL'/webhooks/linq?version=2026-02-03", "subscribed_events": ["message.received"]}'
#    put the returned signing secret in LINQ_WEBHOOK_SECRET

# 5. Voice: create the agent and tools, then attach the Twilio number in the ElevenLabs dashboard
.venv/bin/python scripts/setup_elevenlabs_agent.py --create-webhook

# 6. Smoke tests to your own chat or phone
.venv/bin/python scripts/send_test.py telegram <your chat id> "hello" --buttons
.venv/bin/python scripts/send_test.py call +44<your mobile> --amount 2480.77
```

## Security notes
- `API_TOKEN` goes to Devin in the session prompt, because Devin calls `/api/agent/*` with it, and into the ElevenLabs tool headers. Use a dedicated random value, never a personal credential, and rotate it after the event.
- Webhooks check provider signatures whenever the matching secret is set. Without the secret, anyone who knows the URL can post to it, so set the secrets before exposing the server through ngrok.
- Inbound text from clients, documents and voice notes is treated as data. Devin's prompt says so explicitly, and every action with side effects needs `requires_confirmation`.
