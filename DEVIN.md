# How Alfie uses Devin

## At runtime: Devin is the main agent

| Piece | File |
| --- | --- |
| Client: create a session, read its status and structured output, send and list messages. Uses v3 (`/v3/organizations/{org}/sessions`) when `DEVIN_ORG_ID` is set, otherwise legacy v1 | `alfie/agent/devin.py` |
| Playbook given to every session | `alfie/agent/devin_prompt.py` |
| Tools Devin may call (bearer-token HTTP API) | `alfie/api/agent_routes.py` |
| When a request goes to Devin | `alfie/agent/orchestrator.py` (`_open_ended`) |

How a request flows:
1. A person sends a request with no deterministic fast path.
2. A `tasks` row is created and a Devin session starts, with a structured-output schema of text, links and certificate ids.
3. The person gets "On it" plus a link to watch the session.
4. Devin calls our endpoints, then posts its answer to `POST /api/agent/tasks/{id}/result`.
5. The poller checks the session every 15 s. If the session ends without posting, the poller delivers the last structured output instead, so there is never a duplicate.

Guardrails in the playbook:
- Devin never computes a money figure itself. It quotes engine figures and their certificate ids, or asks `POST /api/agent/verify` for a new certificate.
- Anything with an outside effect goes through `POST /api/agent/notify` with `requires_confirmation: true`, so a person says YES first.
- It never shows the API token to the user.

## What ran today (5 December 2026)

- **Local Devin CLI, twice:** Helen asked "Why was my October payout from Hollybush so much lower than September?" Devin read
  the pipeline, advice and close endpoints, asked Lean to verify four figures of its own, created a PDF breakdown in shared
  storage and posted its answer. All 11 amounts in the answer passed the figure gate.
- **Devin cloud session through the v3 API:** https://app.devin.ai/sessions/6e9219ad7ac0471581cb8a214906f888 - it reached our
  tool API through the public tunnel, checked Helen's pipeline status and posted its reply.
- How we checked: the server log shows each tool call, the audit table records the gate result for every answer, and
  `tests/test_devin.py` covers the client against a mock transport.

## What Devin does not do

The tax answer, the quarterly update, the filing preparation and the explainer videos come from the deterministic engine, so
they are fast and repeatable. Devin handles everything that has no fixed path, using those results as its tools.

## During the build

We did not use Devin or DeepWiki to write the code for this entry.
