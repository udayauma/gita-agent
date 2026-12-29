# Gita Agent

A service that sends one short Bhagavad Gita lesson by email every morning, in plain
English, at the learner's pace, with every claim traceable to its source.

Each lesson combines two layers:

- **The canon** — the verse in Sanskrit, transliteration, and a public-domain English
  translation, from the open [`gita/gita`](https://github.com/gita/gita) dataset.
- **The lens** — a teacher's explanation of that verse, transcribed and translated from
  recorded discourses. The default teacher is Sri Chaganti Koteswara Rao (Telugu).

The repository ships the pipeline, the canon loader, and pack **manifests** (playlist
IDs). It never ships a teacher's content; each deployment generates its own transcripts
into its own storage.

## Status

**Private MVP, re-scoped 2026-12-27.** One learner, one daily job, no database or
vector index. See [`docs/mvp_spec.md`](docs/mvp_spec.md). Built so far: shared record shapes, CI, the canon
loader (`gita canon build`, `gita canon show 2.47`) and transcript ingestion in
two-minute windows (`gita ingest video <id>`), and matching a verse to what the
teacher says about it (`gita embed`, `gita match 12.13`), grouping his talks into
lessons (`gita sequence draft`), and composing a validated lesson that follows a talk
(`gita lesson talk 12`) or a verse (`gita lesson preview 12.13`), and the daily job
(`gita deliver`, with `--dry-run` to send nothing). Quality is measured with
`gita eval faithfulness`, and `gita models watch` reports when the available models
change. Not yet deployed; see [`deploy/README.md`](deploy/README.md).

| Document | Purpose |
|---|---|
| [`docs/mvp_spec.md`](docs/mvp_spec.md) | **Current scope.** The slim MVP being built now; wins where it conflicts with the documents below |
| [`docs/product_spec.md`](docs/product_spec.md) | What we are building, for whom, and what a lesson is |
| [`docs/content_spec.md`](docs/content_spec.md) | Canon, teacher packs, lesson sequence, fixed texts, audit log |
| [`docs/technical_spec.md`](docs/technical_spec.md) | Architecture, protocols, data model, ingestion and delivery, tests and evals, decision log |
| [`docs/task_plan.md`](docs/task_plan.md) | Phased, test-first implementation plan; each phase ends in a reviewed PR |
| [`docs/learnings.md`](docs/learnings.md) | Running log of agentic-development lessons |
| [`docs/archive/`](docs/archive/) | The superseded v0 design (code at git tag `v0-legacy`) |

## Stack (planned)

Python 3.13 · Gemini on Vertex AI · one Cloud Run Job + Cloud Scheduler · Cloud Storage · email.
No agent framework in v1; Google ADK arrives in v2 for reply-to-lesson conversation.

## Development

```
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Transcripts are never committed: `data/` is git-ignored and `tests/fidelity/` enforces it.

## License

Not yet licensed. Open-sourcing is deferred; all rights reserved for now.
