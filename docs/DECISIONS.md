# Architecture decisions

## 2026-12-05: Use Devin via API, iMessage via Linq, no exposed VM

The planned Close agent for the Cognition track uses the Larkhall Coffee Roasters scenario. It checks raw files for issues, scores their severity, and proposes an action.

Before a pipeline or investigation starts, the agent sends a confirmation message and waits for a yes. An urgent escalation can call or message Lewis immediately. The agent dials the accountant only after Lewis says yes. Every automated action goes in the log.

After a human confirms an investigation, an n8n HTTP node starts one session through the Devin API. Devin investigates and writes documentation in Cognition's cloud VM, which has a shell, a browser, and access to the repo. Devin returns investigation notes and README sections through the repo or session messages.

iMessage is the primary contact channel. Linq delivers incoming messages through a webhook, and n8n sends replies through the Linq REST API. Twilio handles voice calls with ElevenLabs. n8n coordinates the workflows, and a logs page shows each automated action.

### Why

Managed services save setup time during a one-day hackathon and avoid a public VM for the team to secure. The Devin API also gives us a concrete way to show how we used Cognition's tools for investigation and documentation.

### What we are not doing

The team will not run its own VM with exposed ports or use a multi-agent swarm. Each confirmed investigation uses one Devin session, following the handbook's [linked guidance on multi-agent systems](https://cognition.com/blog/dont-build-multi-agents).

### Fallback

If Linq iMessage is unavailable at 12:45 London time, use Twilio SMS or WhatsApp. Update the README with the channel we actually use.
