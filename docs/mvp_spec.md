# Gita Agent — MVP Specification (2026-12)

| | |
|---|---|
| **Status** | Draft for Udaya's review. Not yet agreed; open questions in §10. |
| **Owner** | Udaya Pillalamarri |
| **Version** | MVP 2026-12 (private, one learner) |
| **Date** | 2026-12-27 |
| **Relation to the other specs** | This document sets the **scope and architecture** of what is built now. Where it conflicts with `product_spec.md`, `content_spec.md`, `technical_spec.md` or `task_plan.md` (all 2026-09), this document wins. Those remain the reference design for the hosted, multi-learner version and are cited here section by section for everything that is kept. |

---

## 1. Why this document exists

The September specs describe a private service that is already shaped for
many learners: three scheduled jobs, a web service for signed links, a
database, a vector index, an OAuth mail app, three service accounts. On
2026-12-27 an inventory of the cloud project showed that almost none of it
exists (§8), there is no code on `main`, and the plan on file needs about
twenty working sessions plus two thirty-day gates.

The owner's goal is to be receiving real lessons, with the teacher's lens,
within about seven days, on infrastructure light enough for one person.
This spec keeps what a lesson is and what it must never do, and replaces
the machinery around it with the least that delivers that lesson to one
inbox.

## 2. What the MVP does

Every morning Udaya receives one email with one idea from the Bhagavad
Gita:

1. **Where we are** — chapter, verse, position. No streaks, no percentages.
2. **The verse** — Sanskrit, transliteration, and a named English
   translation, copied from the canon.
3. **What it means** — a short plain-English explanation, generated and
   labelled as generated.
4. **From Chaganti garu** — what the teacher says about this verse,
   paraphrased from a stored transcript passage, with a timestamped link
   to the video. If no passage is good enough, the lesson says so and
   goes out canon-only.
5. **A question to carry** — generated and labelled.

That is product spec §6.1 unchanged. The fidelity contract in product spec
§6.2 applies in full; it is the one load-bearing section this MVP does not
touch.

## 3. What is kept, and from where

| Kept | Source |
|---|---|
| Lesson structure and tone | product §6.1, §6.4 |
| Fidelity contract | product §6.2 |
| Canon source, pin, loader rules (originals only, prefix strip, chapter 13 numbering) | content §2 |
| Translation for private use: Sivananda, original text | content §2.5, C1 |
| Lesson sequence as a reviewed file per chapter | content §3 (see §10 Q4) |
| Transcription directly from the YouTube URL with Gemini on Vertex AI, in overlapping windows | content §4.3 |
| Segment record: Telugu, English, timestamps, video ID, verse references | content §4.4 |
| Retrieval order: verse references first, then similarity with a threshold, then canon-only fallback | content §4.5 |
| Composition rules, pre-send validation, banned-word tiers | content §5 |
| Fixed texts: section labels, footer, canon-only line | content §7.5 |
| Provenance on every lesson: model ID, prompt version, canon commit, transcript version | product P0-13 |
| Tests first; deterministic unit tests separate from model-dependent evals; one real call before trusting mocks | technical §12 |

## 4. What changes

| September design | MVP | Why |
|---|---|---|
| Pinecone index for segments | Segment files searched in memory | The three Gita series produce at most a few thousand segments. A lookup by verse reference plus an in-memory similarity check is enough. |
| Firestore for learners, lessons, deliveries | One state file and one lesson record per day, as objects in a private bucket | One learner. |
| Three Cloud Run Jobs (ingest, deliver, digest) | One Cloud Run Job (`deliver`) on one daily schedule; ingestion run by hand from the operator's machine | The series is complete; ingestion is a one-time act. |
| `links` web service: signed tokens, reactions, unsubscribe pages | None. Feedback is a reply to the email; stopping is disabling the schedule | Tokens and pages exist to protect other learners' data. There are none. |
| Gmail API with an OAuth app in production status | Gmail SMTP with an app password (see §10 Q2) | No consent screen, no refresh-token expiry. |
| Weekly ops digest, weekly video poll, Monitoring policies | A failure email from the job, and the existing budget alert | Enough for one operator who is also the learner. |
| Three service accounts, four secrets | One job service account with read/write on one bucket; one secret (mail password) | |
| Bhagavatam series as secondary lens | Not ingested in the MVP | The three Gita series (17 videos, 17.5 h) come first. |

## 5. What is deferred, not deleted

Multi-learner support, the reaction row, unsubscribe links, the welcome
email and primer, reviewers and the review edition, the long-form page,
the story track, corrections, the ops digest, per-call cost accounting
beyond a logged total, and every item in technical spec Appendix B. Each
has a finished design in the September specs and is picked up from there
when a second learner exists.

Open-sourcing is also deferred. The repository is public but unlicensed;
no licence is added in this MVP (§10 Q1).

## 6. Architecture

```
operator's machine (once)                 Cloud Run Job `deliver` (daily)
-------------------------                 -------------------------------
gita canon load   -> data/canon/          read state.json
gita ingest       -> data/segments/       pick today's verse(s) from sequence
gita embed        -> data/embeddings/     copy verse from canon
gita sync         -> gs://<bucket>/       find teacher passage in segments
                                          compose + validate (Gemini, Vertex)
                                          send email (SMTP)
                                          write lesson record, advance state
```

One Python package, `gita/`, with one command-line entry point. The same
code runs on the operator's machine and in the job.

### 6.1 Data, and where it lives

| Data | Form | Location | In git? |
|---|---|---|---|
| Canon snapshot | JSON built from the pinned `gita/gita` commit | bucket, and `data/canon/` locally | No (rebuilt from the pin) |
| Pack manifest (playlist and video IDs) | YAML | `packs/` in the repo | Yes |
| Lesson sequence per chapter | JSON | `packs/` in the repo | Yes |
| Transcript segments | JSON Lines, one file per video | bucket, and `data/segments/` locally | **Never** |
| Segment embeddings | one array file, rebuildable | bucket, and `data/embeddings/` locally | Never |
| Learner state (position, last sent date) | one small JSON object | bucket | No |
| Lesson records (what was sent, with provenance) | one JSON object per day, write-once | bucket | No |

The teacher's transcripts and translations are his content. They are kept
privately for the owner's study and are never committed to this
repository, in any branch, because git history is permanent and the
repository is public. `data/` is git-ignored. The bucket is private and
has object versioning turned on.

### 6.2 Finding the teacher's passage

1. Look up segments whose verse references include today's verse.
2. If none, compare the verse's embedding against all segment embeddings
   in memory and take the best match above the threshold.
3. If none clears the threshold, send the lesson canon-only with the
   fixed line from content §7.5.

The threshold is tuned on hand-checked verses (content §10.2 T5), with a
smaller sample than September planned (§10 Q5).

### 6.3 Sending exactly once

The lesson record for a date is created only if absent. The job composes,
validates, sends, then writes the record and advances the state. If a run
finds a record already present for today, it exits. A crash between send
and write can, rarely, repeat one email on a manual rerun; for one learner
who is also the operator that is acceptable (technical Appendix B holds
the stronger mechanism).

## 7. Requirements

Each cites the September requirement it carries. A requirement not listed
here is not in the MVP.

| ID | Requirement | Carries |
|---|---|---|
| M-1 | One lesson is emailed each morning at a configured local time. | P0-1 |
| M-2 | Lessons follow the sequence file in order; position survives restarts. | P0-2 |
| M-3 | A failed run emails the operator the same day and does not advance position. | P0-3 |
| M-4 | Every lesson has the five parts of §2, in order. | P0-7 |
| M-5 | Sanskrit, transliteration and translation are byte-identical to the canon snapshot and never pass through a model. | P0-9, P0-19 |
| M-6 | The teacher passage cites video ID and timestamp of a stored segment and links to that moment. | P0-10 |
| M-7 | Teacher content comes only from stored segments; with no qualifying segment the lesson is canon-only and says so. | P0-11 |
| M-8 | Only "What it means" and "A question to carry" are generated; both are labelled and pass validation before send. | P0-12 |
| M-9 | Every lesson record stores model ID, prompt version, canon commit and transcript version. | P0-13 |
| M-10 | A sent lesson record is never modified. | P0-15 |
| M-11 | Ingestion is idempotent per window: a rerun skips windows already stored. | P0-20 |
| M-12 | `gita explain <date>` prints a lesson's sources: the Telugu passage, its English, the segment IDs and timestamps. | P0-26 |
| M-13 | No transcript text exists anywhere in the git repository. | new |

## 8. Infrastructure: what exists and what is needed

Inventory of project `gita-agent-prod` on 2026-12-27.

| Piece | State today | MVP needs |
|---|---|---|
| Vertex AI (Gemini) | Enabled; transcription from a YouTube URL proven on a 5-minute clip in September | Use as is; re-verify the model ID |
| Cloud Storage | One private bucket from v0 holding only the probe clip | One private bucket with versioning |
| Cloud Run | API enabled, nothing deployed | One job |
| Cloud Scheduler | API not enabled | Enable; one schedule |
| Secret Manager | Two stale secrets (old AI Studio key, Pinecone key) | One secret: mail app password |
| Service accounts | One from v0 with the Editor role | One narrowly scoped job account |
| Firestore | API not enabled | Not used |
| Pinecone | One empty v0 index | Not used |
| Budget alert | $100/month alert created in September | Keep |
| Transcripts | None | 17 videos ingested once |

Expected cost: a one-time ingestion in the low tens of dollars (technical
§16), then well under a dollar a month.

## 9. How it gets built

A small software factory: the owner holds this spec and the acceptance
checks; agents build, review and fix in a loop; nothing merges without
green checks and the owner's click.

1. **Spec and interfaces** (single-threaded). This document agreed; the
   segment, sequence, state and lesson record shapes fixed as typed
   models with tests; CI in place; review rules in `.greptile/` rewritten
   against this spec.
2. **Modules** (parallel, one branch and PR each). `canon`; `ingest`;
   `retrieval`; `compose` with validation and rendering; `deliver` with
   mail and state.
3. **Gates on every PR.** Lint, types, unit tests; an automated review;
   the fidelity checks M-5, M-7, M-8 and M-13 as tests no builder may
   weaken.
4. **Real runs before trust.** One real video ingested and hand-checked
   before the other sixteen; one real email before the schedule is on.

| Day | Outcome |
|---|---|
| 1 | Spec agreed, record shapes, CI, review rules |
| 2 | Canon loader; ingestion proven on one full video |
| 3 | All 17 videos ingested; retrieval with threshold tuned |
| 4 | Composition, validation, rendering; ten lessons read locally by Udaya |
| 5 | Delivery job deployed; first real lesson in the inbox |
| 6 | Buffer; fixes from reading real lessons |
| 7 | Schedule on; write-up for the learnings log |

## 10. Open questions

| # | Question | Recommendation | Blocking |
|---|---|---|---|
| Q1 | Does the repository stay public while unlicensed? | Owner's call; transcripts never enter it either way | No |
| Q2 | Mail: Gmail SMTP with an app password, or the Gmail API as designed? | App password; revisit with a second learner | Day 5 |
| Q3 | Delivery time and timezone? | 07:00 in the owner's timezone | Day 5 |
| Q4 | Sequence: one verse per lesson, or the reviewed idea-grouping of content §3? | Model-drafted grouping; Udaya reads chapters 1–2 before day one; unreviewed chapters fall back to one verse per lesson | Day 4 |
| Q5 | How many verses are hand-checked to tune retrieval? | Ten rather than twenty | Day 3 |
| Q6 | Remove the empty Pinecone index and the two stale secrets? | Yes, after the MVP runs | No |

## 11. How this spec changes

By pull request, with the reason in the commit. Product spec §6.2 changes
only by the owner's explicit decision. When the MVP has run cleanly and a
second learner is wanted, this document is closed with a dated note and
work resumes from the September specs, carrying forward whatever the MVP
taught.
