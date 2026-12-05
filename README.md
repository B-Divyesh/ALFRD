# ALFRD

Hackathon project.

See the [hackathon notes](docs/hackathon/README.md) for the full event handbook, the official Keane & Keith data pack, pre-hack company research, and the ideas that fit the revealed brief.

**Submission** is due at **15:00 London time on Saturday 5 December 2026**. Submit a demo video of up to two minutes and a repository link with a short README. [BuilderBase](https://builderbase.com/event/alfrd-hackathon-building-the-financial-infrastructure-of-tomorrow)

## Architecture

Planned for the Close route.

- The agent checks Larkhall's raw files, scores issues by severity, and proposes an action.
- A pipeline or investigation waits for a human to reply yes. Urgent cases go straight to Lewis, who must approve any call to the accountant.
- An n8n HTTP node starts one Devin API session per confirmed investigation. Devin investigates and writes notes in Cognition's cloud VM.
- Linq handles iMessage through an inbound webhook and REST replies. Twilio and ElevenLabs handle the voice path. If iMessage is unavailable at 12:45 London time, the fallback is Twilio SMS or WhatsApp.
- n8n coordinates the workflows. A planned logs page shows every automated action. [Architecture decision](docs/DECISIONS.md)

Level reached: TBD
