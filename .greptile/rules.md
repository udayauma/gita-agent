# Review guidelines for gita-agent

Context for the reviewer. The structured rules in `config.json` are the
enforceable checks; this file explains the reasoning so borderline cases
are judged sensibly. The rules are derived from `docs/mvp_spec.md`, which
governs, and from the fidelity contract in `docs/product_spec.md` §6.2.

## What this project is

A private service that emails one short Bhagavad Gita lesson each morning
to one learner, who is also the operator. Each lesson has two layers: the
**canon** (the verse in Sanskrit, transliteration, and a named translation
from the open `gita/gita` dataset, pinned by commit) and the **lens** (a
passage from a teacher's recorded Telugu discourse, transcribed and
translated once by Gemini on Vertex AI and stored privately). The model
writes exactly two things per lesson: "What it means" and "A question to
carry." Everything else is copied from a store.

One Python package, one daily Cloud Run Job, files in a private bucket,
mail by SMTP. No database, no vector index, no web service, no agent
framework. Calibrate accordingly: hypothetical scale, multi-tenancy and
hardening for other users do not matter here and are deliberately deferred
(`docs/mvp_spec.md` §5). Suggesting them is noise.

## Review priorities, highest first

1. **Fidelity.** Model output never reaches the verse fields. Teacher text
   comes only from stored segments and cites one that exists. If nothing
   qualifies, the lesson is canon-only and says so.
2. **The teacher's content stays out of git.** Transcripts and
   translations are his words, kept privately. Nothing under `data/`,
   no real transcript text in fixtures, ever. Git history is permanent
   and this repository is public.
3. **The fidelity tests are the owner's.** `tests/fidelity/` may be
   strengthened by anyone and weakened by no one without her decision.
4. **Send once, never rewrite.** A day's lesson record is created only if
   absent; position advances only after a successful send; failures tell
   the operator.
5. **Secrets.** One secret exists, the mail app password. It is never in
   the repository, the logs, or an image.
6. **Tests with behavior.** Unit tests never touch real services.

## What not to comment on

Formatting, import order, naming, docstrings, and anything a linter
reports. Performance at scale. Missing features that the MVP spec defers.

## How reviews are used

Findings are triaged by the orchestrating agent: real ones are fixed,
wrong ones are answered in the PR with a reason, and gaps in the spec go
to the owner. Routine PRs merge when CI is green and findings are fixed or
answered; changes to the spec or to `tests/fidelity/` wait for the owner
(`docs/mvp_spec.md` §9.4).
