# Connector setup

Account setup recorded on 4–5 December 2026.

| Service | Setup status | Plan and constraints | Configuration |
| --- | --- | --- | --- |
| **Linq** | CLI account verified on 5 December. Dashboard sign-in recorded. | Free/Hobby shared line, capped at 20 contacts. Contacts must text the shared number before the API can send them a message. Supports iMessage with RCS/SMS fallback, reactions and webhooks. | Active token in Aside Vault and local `.env` as `LINQ_API_KEY`. Shared line in `LINQ_NUMBER`. |
| **ElevenLabs** | Existing account and API key. The 4 December setup notes record a successful usage API check. | Free plan with 10,000 monthly credits. The setup notes record 15 minutes of agent calls and four concurrent calls. Carrier charges are separate. | `ELEVENLABS_API_KEY` in local `.env`. |
| **n8n** | Cloud workspace created at `alfrd-2026.app.n8n.cloud`. | The 14-day trial includes 1,000 executions and is recorded as ending on 18 December. No card was entered at setup. | Workspace login in Aside Vault. The local setup notes record a Header Auth credential for the ElevenLabs API. |
| **Twilio** | Email verified. Mobile SMS verification is pending. | Trial telephony setup is pending mobile verification. | See the local account setup notes for the current signup state. |

The account setup was recorded in the local `SETUP-accounts.md`. Linq's read-only account check is `npx -y @linqapp/cli whoami`. [Linq CLI guide](https://linqapp.com/cli)
