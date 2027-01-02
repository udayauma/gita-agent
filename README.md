# Gita Agent

A service that sends one short Bhagavad Gita lesson by email every morning, in plain
English, with every claim traceable to its source.

Each lesson follows a teacher through his recorded talks, a few minutes at a time, and
is laid out as the three steps of Vedantic learning:

- **Shravanam (Listening)** — a link to that stretch of the talk, what he says in it,
  condensed from his own words, and the verses he refers to, copied exactly from the
  open [`gita/gita`](https://github.com/gita/gita) dataset.
- **Mananam (Reflection)** — one thought from what he said and one question to carry.
- **Nididhyasanam (Contemplation)** — a few quiet minutes.

The teacher is Sri Chaganti Koteswara Rao, speaking in Telugu. The repository holds the
code, the prompts and the list of talks. It never holds his words: transcripts are
generated into private storage and stay there.

## Status

**The MVP is live (2026-12-31).** One lesson goes out each morning from a scheduled
Cloud Run Job. What is running:

- Lessons composed from his talks, with verses shown only when he names one.
- Checks before anything is sent: fixed rules, and a second model that confirms
  anything presented as his point and reads the question as a learner would.
- A one-time welcome; reviewers who receive each lesson and reply with feedback by
  email; a weekly summary of that feedback for the owner.
- An evaluation that scores lessons against his own words, and 672 tests on every
  pull request.

**Next: a conversation.** A conversational agent on Google's Agent Development Kit,
with a native iPhone app, so that every lesson can open into a deeper exchange. The
design is in [`docs/agent_design.md`](docs/agent_design.md). Nothing of it is built yet.

| Document | Purpose |
|---|---|
| [`docs/mvp_spec.md`](docs/mvp_spec.md) | **The specification.** What the daily lesson is and how the project is run |
| [`docs/architecture.md`](docs/architecture.md) | What is built: inputs, outputs, what a model writes, tests, checks and evaluation |
| [`docs/agent_design.md`](docs/agent_design.md) | The proposed agent and iPhone app |
| [`CLAUDE.md`](CLAUDE.md) | Working rules for coding agents |
| [`deploy/README.md`](deploy/README.md) | Deployment and operations |
| [`docs/learnings.md`](docs/learnings.md) | A running log of lessons from building this with coding agents |
| `docs/product_spec.md`, `content_spec.md`, `technical_spec.md`, `task_plan.md` | Frozen September 2026 designs for a larger version; reference only |
| [`docs/archive/`](docs/archive/) | The superseded v0 design (code at git tag `v0-legacy`) |

## How it works

Two parts. The first runs rarely and prepares the material; the second runs every
morning. Grey boxes are outside the service, purple boxes are steps, green are stores.

**Preparation, run by hand when talks are added.** His talks are transcribed and
translated in two-minute clips, the verses are copied unchanged from the public
dataset, and the clips are grouped into lessons in his order.

```mermaid
flowchart TD
    talks["His talks on YouTube<br/>17 videos, 17.5 hours"]:::outside
    dataset["Public Gita dataset<br/>pinned version, Sivananda translation"]:::outside

    transcribe["Transcribe and translate<br/>two-minute clips, Telugu to English"]:::step
    canon["Build the canon<br/>701 verses, copied exactly"]:::step
    group["Group clips into lessons<br/>one complete thought each"]:::step
    embed["Embed clips and verses<br/>for matching by meaning"]:::step

    sequence[("Lesson sequence<br/>181 lessons, in his order")]:::store
    bucket[("Private bucket<br/>534 clips, canon, embeddings")]:::store

    talks --> transcribe
    dataset --> canon
    transcribe --> group
    transcribe --> embed
    canon --> embed
    group --> sequence
    embed --> bucket

    classDef outside fill:#EFEFEF,stroke:#5E5E5E,color:#2C2C2C
    classDef step fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef store fill:#E1F5EE,stroke:#0F6E56,color:#04342C
```

**The daily job.** A scheduler starts it at 7:00 AM Eastern. It picks the next lesson,
a writer model drafts it, fixed rules and a second "judge" model check it, and one
email goes out. The position moves on only after the send.

```mermaid
flowchart TD
    scheduler["Scheduler<br/>7:00 AM Eastern, daily"]:::outside
    pick["Pick today's lesson<br/>next in the sequence"]:::step
    compose["Compose<br/>writer model drafts the lesson"]:::step
    check["Check<br/>fixed rules, then the judge"]:::step
    send["Send the email<br/>one lesson a day"]:::step
    record["Record and advance<br/>position moves to the next lesson"]:::step

    bucket[("Private bucket<br/>position, clips, canon")]:::store
    judge["Judge model<br/>reads thought and question"]:::outside
    inbox["The learner's inbox<br/>one lesson email"]:::outside
    lesson[("Lesson record<br/>written once, per day")]:::store

    scheduler --> pick --> compose --> check --> send --> record
    bucket --> pick
    bucket --> compose
    judge --> check
    send --> inbox
    record --> lesson

    classDef outside fill:#EFEFEF,stroke:#5E5E5E,color:#2C2C2C
    classDef step fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef store fill:#E1F5EE,stroke:#0F6E56,color:#04342C
```

The same run also collects feedback that reviewers have sent by email, and on Sundays
sends the owner a summary of it. The full account, with what a model writes and what
is copied, and how quality is checked, is in
[`docs/architecture.md`](docs/architecture.md).

## Stack

Python 3.13 · Gemini on Vertex AI · one Cloud Run Job + Cloud Scheduler · Cloud Storage ·
email over Gmail. No database and no vector index. Planned for the agent: Google ADK, a
Cloud Run service, and a SwiftUI iPhone app.

## Development

```
python3.13 -m venv .venv-mvp && . .venv-mvp/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Transcripts are never committed: `data/` is git-ignored and `tests/fidelity/` enforces it.

## License

Not yet licensed. Open-sourcing is deferred; all rights reserved for now.
