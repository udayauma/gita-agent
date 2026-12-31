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
- An evaluation that scores lessons against his own words, and 641 tests on every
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
