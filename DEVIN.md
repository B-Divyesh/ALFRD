# How Proven uses Devin

## At runtime: Devin is the main agent

| Piece | File |
| --- | --- |
| Client: create a session, read its status and structured output, send and list messages. Uses v3 (`/v3/organizations/{org}/sessions`) when `DEVIN_ORG_ID` is set, otherwise legacy v1 | `proven/agent/devin.py` |
| Playbook given to every session | `proven/agent/devin_prompt.py` |
| Tools Devin may call (bearer-token HTTP API) | `proven/api/agent_routes.py` |
| When a request goes to Devin | `proven/agent/orchestrator.py` (`_open_ended`) |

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

## Status today

- The Devin integration is implemented and tested against a mock transport (`tests/test_devin.py`).
- With no `DEVIN_API_KEY` in `.env`, the orchestrator answers through its local fast path and says the research agent isn't connected.
- _Fill in after the live run: session link(s), what was asked, and how we checked the result._

## During the build

_If the team used Devin for any part of the code, say here what it was asked to do and how we reviewed and
tested the diff. If not: "We did not use Devin to write code for this entry."_
