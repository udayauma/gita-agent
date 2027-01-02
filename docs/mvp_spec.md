# Gita Agent — MVP Specification (2026-12)

| | |
|---|---|
| **Status** | Agreed by Udaya 2026-12-27 as the working spec for the MVP. Decisions and the one remaining open question are in §10. |
| **Owner** | Udaya Pillalamarri |
| **Version** | MVP 2026-12 (private, one learner) |
| **Date** | 2026-12-27 |
| **Relation to the other specs** | This document sets the **scope and architecture** of what is built now. Where it conflicts with `product_spec.md`, `content_spec.md`, `technical_spec.md` or `task_plan.md` (all 2026-09), this document wins. Those remain the reference design for the hosted, multi-learner version and are cited here section by section for everything that is kept. The September documents are frozen: work proceeds from this spec, and they are not edited while the MVP is being built. |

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

Every morning Udaya receives one email that follows her teacher through
his talks on the Bhagavad Gita, one complete thought at a time
(decided 2026-12-28; the reasons are in §6.7):

Before the first lesson the learner receives a **welcome**, once: where
the Gita comes from, how each lesson is laid out, what is his and what is
written for the lesson, and when lessons arrive. Its text is pack content
(`welcome.txt`), reviewed by the owner, and it is never sent twice
(decided 2026-12-31, after the first real lesson arrived with nothing to
introduce it; the September design is product spec §8.1).

**Reviewers.** The owner may register other people to receive each
lesson and comment on it (decided 2026-12-31; her sister is the first).
A reviewer receives the welcome once, with a note on giving feedback, and
then the same lesson as the learner each day, with that note at its foot.
The learner's lesson is sent and recorded first; a reviewer who cannot be
reached is reported to the owner and never delays or repeats the
learner's lesson. Reviewers share the learner's position: they do not
have a sequence of their own. Their addresses are kept in the private
store and never in this repository. Each is labelled a reviewer in that
list, and a reviewer's lesson opens with one line saying so. Reviewers
are busy people doing the owner a favour: "whatever they can do should be
sufficient", and they are not to be chased (owner, 2026-12-31). A
reminder goes to a reviewer only when the owner asks for one. It is one
short, kind note, and the system refuses it within fourteen days of that
person's last reply or of an earlier reminder, and after two reminders
with no reply.

**Feedback.** A reviewer, or the learner, replies to a lesson email in
their own words. Each morning, and every hour through the day, the job
reads the sending mailbox, files what registered people wrote in the
private store against the lesson. A reviewer's reply is not sent on to
the owner; she sees who replied in her Sunday summary, and the replies
are read at the next working session. The learner's own reply is acknowledged to her once, naming the
lesson and the part it was filed against. Mail from anyone else is
left untouched. A reply is read by a person; nothing in it is acted on
by the system: it is brought to the next working session, and a change
it leads to is proposed for review. On Sundays the owner alone receives a short summary: for
each reviewer, how many replies came that week and on which lessons, or
that there were none, and whether a reminder is possible.

The lesson opens with **Where we are** (which talk, how far through it,
and the lesson's place in the whole; no streaks, no percentages), followed
by **Today's lesson**, one generated line naming the teacher and saying
what he talks about in this stretch, so that a lesson is never opened
cold. That line describes
his words, so the judge model compares it with them, and a line it does
not confirm is left out (decided 2026-12-31). The lesson then follows the
three steps of Vedantic learning, each named in the lesson with its
English meaning (decided 2026-12-29):

**Shravanam (Listening)**

1. **The link** — first, a link that opens the video where the stretch
   begins.
2. **From Chaganti garu** — what he says in this stretch of the talk,
   condensed from the stored transcript of two or three consecutive
   clips.
3. **The verse** — the verse or verses he refers to there, each under
   its number: Sanskrit, transliteration, and a named English
   translation, copied from the canon. If he names none, no verse is
   shown (decided 2026-12-31; §6.7). The email's subject carries the
   lesson number and no verse number.
4. **What it means** — when a verse is shown, a short plain-English
   explanation of the verse and his point about it, generated and
   labelled as generated.

**Mananam (Reflection)**

5. **A thought and a question** — his point in one plain line, then one
   question that follows from it. Both are generated and labelled. The
   thought is shown as his point, so before a lesson is sent the judge
   model (§6.8) compares it with his own words. A thought the judge does
   not fully support is rewritten, and if none is confirmed the lesson
   shows the question alone that day (decided 2026-12-29, after the owner
   rated 29 questions and the first evaluation found thoughts that said
   more than he did). The question is read by the judge model too, as a
   reader would read it: it must be plain on one reading what she is
   being asked to look at, it must follow from the thought, and it must
   bring in nothing that is not there. A question the judge cannot follow
   is rewritten. If none passes, the last one that met the fixed rules is
   sent, because a lesson is not withheld over its question (decided
   2026-12-31, after the first real lesson carried a question the owner
   could not follow).

**Nididhyasanam (Contemplation)**

6. **A closing line** — one short invitation to sit quietly with the
   lesson. It is the same every day and is not written by the model.

The parts of a lesson are those of product spec §6.1; their order, and
what leads, are changed by §6.7. The fidelity contract in product spec
§6.2 applies in full; it is the one load-bearing section this MVP does not
touch.

## 3. What is kept, and from where

| Kept | Source |
|---|---|
| Lesson structure and tone | product §6.1, §6.4 |
| Fidelity contract | product §6.2 |
| Canon source, pin, loader rules (originals only, prefix strip, chapter 13 numbering) | content §2 |
| Translation for private use: Sivananda, original text | content §2.5, C1 |
| Lesson sequence as a file per chapter | content §3, with the MVP's limit in §6.4 |
| Transcription directly from the YouTube URL with Gemini on Vertex AI, in overlapping windows | content §4.3, with the MVP's window size and checks in §6.6 |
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
| Three Cloud Run Jobs (ingest, deliver, digest) | One Cloud Run Job (`deliver`) on one daily schedule; ingestion run once from the operator's machine, by the agent on the owner's go-ahead, with the owner spot-checking the result | The series is complete; ingestion is a one-time act. |
| `links` web service: signed tokens, reactions, unsubscribe pages | None. Feedback is a reply to the email; stopping is disabling the schedule | Tokens and pages exist to protect other learners' data. There are none. |
| Gmail API with an OAuth app in production status | Gmail SMTP with an app password (§10 Q2) | No consent screen, no refresh-token expiry. |
| Weekly ops digest, weekly video poll, Monitoring policies | A failure email from the job, and the existing budget alert | Enough for one operator who is also the learner. |
| Three service accounts, four secrets | One job service account with read/write on one bucket; one secret (mail password) | |
| Bhagavatam series as secondary lens | Not ingested in the MVP | The three Gita series (17 videos, 17.5 h) come first. |

## 5. What is deferred, not deleted

Multi-learner support (each person at their own place in the sequence),
the reaction row, unsubscribe links, the review edition with its raw
sources, the long-form page,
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
smaller sample than September planned: ten verses (§10 Q5).

### 6.3 Sending exactly once

The lesson record for a date is created only if absent. The job composes,
validates, sends, then writes the record and advances the state.

The lesson records are the truth about what was sent; the state file is a
convenience derived from them. Every run begins by reconciling the two:
if the newest lesson record's lesson number is at or beyond the state's
next lesson, the state is repaired to one past it before anything else
happens. So a run that wrote the record but failed to advance the state
cannot cause the same lesson to be sent again the next day (M-2).

After reconciling, if a record already exists for today, the run exits.
A crash between the send and the record write can, rarely, repeat one
email on a manual rerun; for one learner who is also the operator that is
acceptable (technical Appendix B holds the stronger mechanism).

### 6.4 How many verses in a day

*Superseded by §6.7 for the daily lessons; kept for the verse-led track.*

A lesson covers one verse by default. Verses are grouped when they form a
single thought that does not stand apart, for example one sentence
running across two verses. The model proposes the grouping for each
chapter, aiming for lessons short enough to take in at one sitting: as a
guide, two or three verses at most. This is a guide and not an enforced
limit. The owner reads the real lessons, and the grouping guidance is
adjusted from her feedback rather than fixed in advance. A chapter whose
grouping has not been drafted is sent one verse a day.

### 6.5 Language

Python 3.13 throughout, as in technical spec D21. Rust is of interest to
the owner as a learning project and is taken up separately, after the MVP
runs.

### 6.6 Transcription windows

Decided on 2026-12-28 from the first real run and the owner's listening
check (milestone 2). It replaces the ten-minute windows of content §4.3.

- **Two-minute windows, ten seconds of overlap.** Given ten-minute clips,
  the model transcribed the start of each faithfully, thinned out the
  rest, and spread invented timestamps over the whole clip; about a third
  of one window's speech was missing and links were up to three minutes
  off, all reported as high confidence. In two-minute clips it stays
  accurate.
- **One passage per window, timed by the window.** A passage's start and
  end are the clip's own. The model is never asked for a timestamp, so a
  link can be off by at most the length of a window.
- **Completeness is judged from outside the model.** A clip with too
  little Telugu for its length is asked for again; one that stays sparse
  is kept at low confidence and stays out of lessons; a passage sparse
  against its own video is capped at medium.
- **Model: `gemini-3.8-flash`.** The September model failed on real
  windows where this one did not. A model change is re-verified on a real
  clip before it is adopted.
- A passage may begin or end mid-sentence; its neighbour repeats those
  seconds. Translation choices that are both defensible (for example
  *manasu* as "mind" or "heart") are left as the model gives them for
  now and noted for the owner's father to review later.

### 6.7 Lessons follow the teacher

Decided by the owner on 2026-12-28, after the whole corpus was
transcribed and counted. It replaces the verse-by-verse sequence that
this spec inherited from September (content §3) and supersedes §6.4.

**Why.** The three series are talks on themes, not a verse-by-verse
commentary. He names 46 of the 701 verses. A lesson built around each
verse in turn would have his voice on about a third of days at best, and
three quarters of what he says would never appear. Following his talks
uses all of it, in the order he chose to teach it.

**The sequence.** The talks are taken in pack order: the eight Gita
talks, the eight Bhakti Yoga talks, then Geeta Vaibhavam. (The owner may
move Geeta Vaibhavam to second place; that is a change to the order of
sources in the manifest.) Within a talk, consecutive two-minute clips
are grouped into lessons, each a run in which he develops one thought to
a resting point: a story with its point, a verse with his explanation.
The model proposes the grouping, guided towards two or three clips and
never more than four; it marks runs with no teaching (an opening
invocation, closing formalities) to be skipped. The grouping is stored
with the pack as a list of clip identifiers and short editor's notes,
never transcript text, and the learner's position is a lesson number in
that list (M-2). On the first talk this gave ten lessons from thirty
clips; the whole corpus should come to roughly six months of daily
lessons. Two or three clips is guidance, to be tuned from the owner's
reading like the verse grouping before it. Four is the one enforced
bound: the checker refuses a longer run so that a single lesson cannot
swallow a large part of a talk. The owner can change that number.

**The verse.** What a lesson shows from the canon, in order of
preference:

1. the verses he recites or names in that stretch. If he names many,
   the lesson shows the few he dwells on most (as a guide, up to three)
   and lists the rest by number;
2. if he names none, no verse. The lesson is his passage, a thought and
   a question.

The owner decided this on 2026-12-31. The first real lesson was a general
introduction to the Gita in which he names no verse, and the system
attached 18.78 because it mentions Krishna and Arjuna; she found it
arbitrary and hard to follow. He names a verse himself in 123 of the 181
lessons. The other 58 show none. The earlier rule (the one verse closest
in meaning, when it clears the pack's threshold, under a label that says
the system chose it) remains in the code behind the pack setting
`retrieval.suggest_verses`, which is off. It can be turned on again if the
matching is tuned on hand-checked verses (§10 Q5), which has not been
done.

Whatever is shown is copied from the canon exactly (M-5). A verse the
system chose is never presented as one he cited.

**What stays.** His section is condensed only from the stored clips of
that lesson and cites them (M-6, M-7). A lesson with no usable condensation
(a run that turns out to be recitation only) is skipped, not padded.
Validation, provenance, send-once delivery and the fidelity tests are
unchanged.

**What is set aside.** Verse-led composition (a verse first, then his
passage if one matches) remains in the code and its tests, unused by the
daily job. It is the basis for a later "read the Gita in order" track.

### 6.8 Evaluation

Decided by the owner on 2026-12-29: an evaluation framework exists before
the daily email goes live.

**Models are pinned and generally available.** Every model is named
explicitly in the pack; nothing moves to a newer model by itself. Only
models whose launch stage is GA are used. The model and prompt version
are recorded on every transcript passage and every lesson (M-9).

**Knowing that a model is new.** The model catalogue reports a name and
a launch stage and nothing else: no release date, no ranking, no price.
"The latest model" therefore cannot be read from it. A copy of the list
is kept, and a daily check compares it with a fresh one. A model that is
newly listed and GA, or newly promoted to GA, is a candidate; the owner
is told. A model the project depends on that disappears or leaves GA is
a warning. Whether a candidate is better is decided by the suites below
and by the owner, never by the check.

**The suites.**

| Suite | Question it answers | Scored by | Needs from the owner |
|---|---|---|---|
| Faithfulness | Is every statement in his condensed passage in the source clips? | A judge model, sentence by sentence | Nothing to start; ratings later to calibrate the judge |
| Transcription | Are the Telugu and the English what he said? | Comparison with corrected reference clips | About ten clips corrected once (the owner or her father) |
| Grouping | Is each lesson one complete thought? | Comparison with boundaries the owner marks | Boundaries marked on two talks |
| Questions | Is the question plain and worth carrying? | A judge model calibrated on the owner's ratings | About thirty questions rated |

A judge is a scorer: a model, different from the one that wrote the
text, that grades it against a rubric. It has blind spots and is noisy
on borderline cases, so it is tested with planted errors, calibrated
against the owner's own ratings, and its "partly" verdicts count half
and do not raise an alarm by themselves.

**When evaluation runs.**

| Trigger | What runs | Result |
|---|---|---|
| Every lesson sent | The faithfulness check on that lesson | Stored with the lesson; an unsupported sentence emails the owner |
| A change to a prompt, a model name or composition code | The full set, before the change merges | The scores go in the pull request |
| A new GA model is discovered | The full set on the candidate beside the current model, with cost | A report to the owner; nothing switches without her decision |
| Monthly | The full set on the current model | Compared with the baseline |

**Drift.** Each suite has a baseline run. A later run is drift when its
score falls below the baseline by more than the pack's tolerance, or
when it contains an unsupported sentence the baseline did not. Drift
emails the owner with the scores and the flagged cases.

**Re-transcribing.** The transcripts are redone with a newer model only
when the transcription suite shows a clear improvement and the owner
agrees after checking a sample, because it costs money and changes what
lessons are built from. The window plan is unchanged, so passages keep
their identifiers and the lesson sequence stays valid; lessons already
sent are never altered (M-10) and keep the transcript version they were
made from.

**Where results live.** Reports, the baseline and the saved model list
are in the private bucket under `evals/`. A report may quote single
sentences the judge flagged; it holds no other transcript text.

## 7. Requirements

Each cites the September requirement it carries. A requirement not listed
here is not in the MVP.

| ID | Requirement | Carries |
|---|---|---|
| M-1 | One lesson is emailed each morning at a configured local time. | P0-1 |
| M-2 | Lessons follow the pack's talk sequence in order (§6.7); position survives restarts. | P0-2 |
| M-3 | A failed run emails the operator the same day and does not advance position. | P0-3 |
| M-4 | Every lesson has the parts of §2, in that order; the verse and "What it means" appear only when a verse is shown. | P0-7 |
| M-5 | Sanskrit, transliteration and translation are byte-identical to the canon snapshot and never pass through a model. | P0-9, P0-19 |
| M-6 | The teacher passage cites video ID and timestamp of a stored segment and links to that moment. | P0-10 |
| M-7 | Teacher content comes only from stored segments. A talk-led lesson with no usable teacher content is skipped; a verse-led lesson with none is canon-only and says so. | P0-11 |
| M-8 | Only "Today's lesson", "What it means" and the thought and question under Mananam are generated; they are labelled and pass validation before send. | P0-12 |
| M-9 | Every lesson record stores model ID, prompt version, canon commit and transcript version. | P0-13 |
| M-10 | A sent lesson record is never modified. | P0-15 |
| M-11 | Ingestion is idempotent per window: a rerun skips windows already stored. | P0-20 |
| M-12 | `gita explain <date>` prints a lesson's sources: the Telugu passage, its English, the segment IDs and timestamps. | P0-26 |
| M-13 | No transcript text exists anywhere in the git repository. | new |
| M-14 | A verse the system chose by similarity is labelled as such and never presented as one the teacher cited. System-chosen verses are switched off in the pack (owner, 2026-12-31); the rule holds if they are ever switched on. | new (owner, 2026-12-28) |
| M-17 | A welcome is sent once, before or alongside the first lessons, and never again. | P0-5 (owner, 2026-12-31) |
| M-19 | Registered reviewers receive a welcome once and then each day's lesson after the learner has hers. A failure to reach a reviewer is reported and never affects the learner's lesson. Their addresses exist only in the private store. | P1-1 (owner, 2026-12-31) |
| M-20 | Written replies from the learner and from registered reviewers are stored privately against the lesson. A reviewer's reply is not forwarded to the owner (her decision, 2027-01-02; before that it was). Mail from anyone else is left alone, and nothing in a reply is acted on automatically. | P1-1 (owner, 2026-12-31) |
| M-21 | A weekly summary of reviewers' replies goes to the owner only, at most once a week. | P1-1 (owner, 2026-12-31) |
| M-22 | A reminder goes to a reviewer only when the owner asks, at most once in fourteen days, never within fourteen days of a reply, and no more than twice without a reply. | P1-1 (owner, 2026-12-31) |
| M-23 | The mailbox is read every hour as well as before the lesson. The note at the foot of a reviewer's lesson offers four faces to rate it by (poor, okay, good, really good) and room for their own words; the face a reply gives is stored with it. The learner's own reply is acknowledged to her at most once, naming the lesson and the part it was filed against, and is kept as a rating of that lesson. Stored replies can be listed beside what the lesson said and marked as dealt with; none changes a lesson, a prompt or a setting by itself. | Owner, 2027-01-02 |
| M-18 | Lines shown as his (the thought, "Today's lesson") reach a lesson only when the judge confirms them against his words; the question is rewritten when the judge cannot follow it. | new (owner, 2026-12-29 and 2026-12-31) |
| M-15 | Models are named explicitly and are generally available; a change of model or prompt is evaluated before it is adopted, and never happens by itself. | new (owner, 2026-12-29) |
| M-16 | The owner is told by email when evaluation shows drift, when a sent lesson contains an unsupported sentence, and when the available models change. | new (owner, 2026-12-29) |

## 8. Infrastructure: what exists and what is needed

Inventory of project `gita-agent-prod` on 2026-12-27.

| Piece | State today | MVP needs |
|---|---|---|
| Vertex AI (Gemini) | Enabled; transcription from a YouTube URL proven on a 5-minute clip in September | Re-verified 2026-12-28: `gemini-3.8-flash` (§6.6) |
| Cloud Storage | One private bucket from v0 holding only the probe clip | One private bucket with versioning |
| Cloud Run | API enabled, nothing deployed | One job |
| Cloud Scheduler | API not enabled | Enable; one schedule |
| Secret Manager | Two stale secrets (old AI Studio key, Pinecone key) | One secret: mail app password |
| Service accounts | One from v0 with the Editor role | One narrowly scoped job account |
| Firestore | API not enabled | Not used |
| Pinecone | One empty v0 index, deleted 2026-12-27 | Not used |
| Budget alert | $100/month alert created in September | Keep |
| Transcripts | None | 17 videos ingested once |

Expected cost: a one-time ingestion in the low tens of dollars (technical
§16), then well under a dollar a month.

## 9. How it gets built

A small software factory: the owner holds this spec and the acceptance
checks; agents build, review and fix in a loop; routine work merges on
green checks and a clean review, and the owner is asked where her
judgement is the point (§9.4).

### 9.1 The loop

```mermaid
flowchart TD
    spec["Spec and acceptance checks<br/>(owner)"] --> queue["Task queue<br/>small tasks, each citing M-n"]
    queue --> build["Builder agent<br/>one task, one branch, tests first"]
    build --> pr["Pull request"]
    pr --> ci{"CI<br/>lint, types, unit tests,<br/>fidelity checks"}
    ci -- "red" --> build
    ci -- "green" --> review{"Review<br/>Greptile, then agent triage"}
    review -- "real findings" --> build
    review -- "clean, routine" --> main["main"]
    review -- "clean, protected" --> owner{"Owner decides"}
    owner -- "changes wanted" --> build
    owner -- "approve" --> main
    main --> run["Milestone<br/>owner tests the real thing"]
    run -- "what we learned" --> spec
    run --> log["learnings.md"]
```

Read it as three nested loops. The inner loop (builder, CI) runs without
anyone watching until the checks are green. The middle loop (review)
sends real findings back to the builder. The outer loop is the owner's:
decide the protected changes, test what the system actually produced at
each milestone (§9.7), and change the spec when reality disagrees with
it.

### 9.2 Who does what

| Role | Who | Owns |
|---|---|---|
| Owner | Udaya | This spec, protected changes (§9.4), the milestone tests (§9.7), every decision in §10 |
| Orchestrator | The lead agent session | Splitting work into tasks, briefing builders, triaging review findings, merging routine PRs, integration and end-to-end runs, the session report, the learnings log |
| Builders | Parallel agent sessions, one per module, each in its own worktree and branch | Tests first, then code, for one task |
| Reviewer | Greptile, on every pull request | Findings against the rules in `.greptile/` |
| Gate | GitHub Actions | Lint, types, unit tests, and the fidelity checks |

### 9.3 How Greptile is used

- Greptile reviews each pull request when it is opened, using the rules
  and context files in `.greptile/` on the base branch. Those rules are
  rewritten against this spec before the first code PR; rules describing
  the September architecture would flag correct code.
- The orchestrator reads the review, checks each finding against the code
  and this spec, and sorts it: real (fix it), wrong (say why in the PR),
  or a spec gap (raise it with the owner). Real findings go back to the
  builder.
- After fixes, a re-review is requested with an `@greptileai` comment.
  Greptile edits its original summary in place rather than posting a new
  one, so the triage watches that comment's update time.
- A PR merges when CI (continuous integration: the automatic lint, type
  and test checks) is green and the findings are fixed or answered; who
  merges is set by §9.4. Greptile never approves or merges on its own.
- Reviews cost credits. Pull requests are sized to one module or one
  task: small enough to review well, not so small that credits go on
  trivia. Docs-only changes can skip review at the owner's discretion.
- If Greptile is unavailable, the orchestrator runs an agent code review
  instead and says so in the PR, so the loop never waits on one service.

### 9.4 Who merges, and when the owner is asked

Agreed by the owner on 2026-12-27, and loosened by her on 2026-12-31,
the day the first lesson was sent. That day she was asked for a go-ahead
about a dozen times; she said: "it's time to loosen the guardrails a
little bit", and approved the lists below.

**The orchestrator does these without asking:**

- Merges a PR once CI is green and Greptile's findings are fixed, or
  answered with a reason in the PR. This includes a change to this spec
  that records a decision the owner made in conversation; the PR quotes
  her decision.
- Redeploys the daily job after a merge, followed by a dry run that
  composes a lesson. A plain dry run composes nothing once the day's
  lesson has been sent, so the dry run is given tomorrow's date
  (`deploy/README.md`).
- Runs evaluations and sample lessons that cost under about a dollar.
- Sends a lesson again to the owner's own inbox for her to read.
- Starts parallel agents on independent tasks.

**The owner decides (the protected list):**

- Loosening or deleting a fidelity test: verse copied exactly (M-5),
  teacher content only from stored segments (M-7), generated text
  labelled and validated (M-8), no transcripts in git (M-13).
- A change to this spec that is the orchestrator's idea and not her
  decision.
- Sending email to anyone but her, registering a new recipient, or
  changing the schedule.
- A full ingestion or re-transcription, or any spend above about five
  dollars.
- Deleting anything that cannot be recreated, force-pushing, pushing
  directly to `main`, or changing access permissions and secrets.

**Check-ins at milestones.** In place of single questions, the
orchestrator gathers what needs her and brings it at a milestone: for
example when reviewers go live, after a week of lessons, and when the
evaluations run by themselves. It still reaches out sooner whenever her
judgement is the point.

`main` is protected in GitHub so that a merge with red CI is refused for
everyone. Nobody pushes to `main` directly.

**How the owner follows along without reading code:**

- Every PR description says in plain English what was built, which M-n
  requirements it covers, which tests were added, and the test results.
- Each working session ends with a short report: what merged, what
  Greptile found, what was pushed back on and why, and what is waiting
  for the owner.
- The orchestrator reaches out whenever something needs the owner's
  judgement, whether or not it is on the list: an ambiguity in this spec,
  a surprising result, a trade-off between requirements.
- The owner's real review is of the output, at the milestones in §9.7.

### 9.5 Rules of the factory

1. **Spec and interfaces first, single-threaded.** This document agreed;
   the segment, sequence, state and lesson record shapes fixed as typed
   models with tests; CI in place; `.greptile/` rewritten.
2. **Modules in parallel, one branch and PR each.** `canon`; `ingest`;
   `retrieval`; `compose` with validation and rendering; `deliver` with
   mail and state.
3. **Builders cannot weaken the acceptance checks.** The tests for M-5,
   M-7, M-8 and M-13 (the fidelity tests) change only by the owner's
   decision.
4. **Real runs before trust.** One real video ingested and hand-checked
   before the other sixteen; one real email before the schedule is on.
5. **Housekeeping travels with the work.** Each merged PR updates the
   README status and the GitHub repository description when what the
   project is or does has changed, and adds to `learnings.md` when
   something was learned.

### 9.6 Branches

`main` is the only long-lived branch. Each piece of work lives on a short
branch that is deleted when its PR merges.

| Branch or tag | State |
|---|---|
| `main` | Trunk; protected (CI required, no force-push) |
| `v0-legacy` (tag) | The v0 code; kept |
| `mvp/2026-12-spec`, `mvp/day1-skeleton`, `phase-1/skeleton` | Merged and deleted 2026-12-27 |
| `day2/canon`, `day2/ingest` | Merged and deleted 2026-12-28 |
| `chore/add-license` | Deleted 2026-12-27 unmerged; open-sourcing deferred |

### 9.7 Milestones and what the owner tests

Progress is tracked by milestones, each ending in something the owner
can try herself. A milestone is passed when she says so. Times are rough.

| # | Day | What exists | What Udaya does | Passes when |
|---|---|---|---|---|
| 0 | 1 | Agreed spec; record shapes; CI; review rules | Reads a one-page summary of the four record shapes (10 min) | The shapes make sense to her and the first reviewed PR has merged |
| 1 | 2 | Canon loaded | Reads five verses as the system prints them, against a Gita she trusts (15 min) | Sanskrit, transliteration and translation are right and attributed |
| 2 | 2 | One full video transcribed | Plays the video at ten timestamps and compares with the Telugu and English segments (30 min) | The Telugu is what he says and the English is faithful. **Her yes releases the other sixteen videos (the main spend).** Passed 2026-12-28 on the second run (§6.6). |
| 3 | 3 | All 17 videos transcribed; passage matching | For ten verses, reads the passage the system matched (30 min) | Each passage is about its verse, or is correctly reported as "none found" |
| 4 | 4 | Ten complete lessons, on screen | Reads them as she would in the morning; notes on tone, length, grouping, and whether the teacher's passage rings true (45 min) | She would be glad to receive them. Her notes adjust the prompts and the grouping guidance. |
| 5 | 5 | Job deployed | Creates the Gmail app password; approves the deploy; receives one test lesson and opens it on her phone (20 min) | It arrives, reads well on the phone, and the video link opens at the right moment |
| 6 | 7 | Schedule on | Approves switching it on; reads the first scheduled lessons | A lesson arrives at 07:00 Eastern without anyone touching anything |

Day 6 is buffer for whatever milestones 4 and 5 turn up. After milestone
6 the owner's feedback on daily lessons is the input to the next round.

## 10. Decisions and open questions

Decided by the owner on 2026-12-27:

| # | Question | Decision |
|---|---|---|
| Q1 | Does the repository stay public while unlicensed? | Yes. No licence for now; transcripts never enter it. |
| Q2 | Mail mechanism? | Gmail SMTP with an app password, stored as the one secret. |
| Q3 | Delivery time? | 07:00 America/New_York. |
| Q4 | One verse per lesson, or grouped by idea? | Grouped where the model proposes that verses form one thought; short lessons as a guide, no hard limit; tuned from the owner's feedback on real lessons (§6.4). |
| Q7 | Language? | Python for the MVP; Rust discussed separately later (§6.5). |
| Q9 | Evaluation before going live? (2026-12-29) | Yes: pinned GA models, a daily model-list check, four suites, runs on the triggers in §6.8, drift emailed to the owner. |
| Q10 | After the first real lesson (2026-12-31)? | A one-time welcome and a line at the top of each lesson; a verse only when he names one, and none in the subject; the question checked by the judge as a reader would read it (§2, §6.7). |
| Q11 | Who else receives lessons, and how do they comment? (2026-12-31) | Reviewers the owner registers, her sister first; written replies to the lesson email, collected from the sending mailbox (§2, M-19, M-20). |
| Q8 | What is a lesson built around? (2026-12-28) | His talks, in order, two or three clips to a lesson; the verses he refers to from the canon; a system-chosen verse only when close in meaning; otherwise none (§6.7). |

Set by recommendation, to be revisited if the owner prefers otherwise:

| # | Question | Working answer |
|---|---|---|
| Q5 | How many verses are hand-checked to tune retrieval? | Ten. |

Still open:

| # | Question | Recommendation | Blocking |
|---|---|---|---|
| Q6 | Remove the two stale secrets (`google-api-key`, `pinecone-api-key`)? The empty Pinecone index `gita-videos` was deleted on 2026-12-27 at the owner's instruction. | Yes, after the MVP runs | No |

## 11. How this spec changes

By pull request, with the reason in the commit. Product spec §6.2 changes
only by the owner's explicit decision. When the MVP has run cleanly and a
second learner is wanted, this document is closed with a dated note and
work resumes from the September specs, carrying forward whatever the MVP
taught.

## 12. Backlog

Ideas the owner wants to revisit. Nothing here is a requirement, and none
of it is built until it moves into §7 by the owner's decision. Each entry
says where it came from, so that it can be picked up without the
conversation that produced it.

| # | Idea | Why it is not in the MVP yet | Revisit |
|---|---|---|---|
| B1 | **Lessons grouped by theme.** A lesson that gathers clips on one subject from different places in a talk, or from different talks. (2026-12-30, from marking lesson boundaries: he returns to the forms of the divine several clips after first raising them.) | A lesson is one continuous stretch (§6.7), so that one link plays it through and every connection between its sentences is his, not ours. A lighter first step is a line in a later lesson pointing back to the earlier one on the same subject. | While the first lessons are being reviewed |
| B2 | **Feedback from reviewers.** Taken up on 2026-12-31 as M-19 and M-20: reviewers are registered privately and reply by email. Following up with a quiet reviewer was taken up the same day as M-21 and M-22: a weekly summary for the owner, and a reminder only on her word. Still open: voice notes; fixed questions that can be counted; feeding what reviewers say into the evaluation suites (§6.8). | The first version is plain written replies, so that the owner's sister can start. | After a few weeks of replies |
| B3 | **Clips that teach but do not earn a lesson.** Today the grouping must place every clip in a lesson unless it holds no teaching at all (§6.7). An aside or a passing illustration has to join a neighbour or become a thin lesson. (2026-12-30, same exercise.) | Not yet known how often it happens. | After the owner has marked boundaries on both labelled talks |

## 13. After the MVP: the agent

Decided by the owner on 2026-12-31, the day the MVP went live. The daily
email stays exactly as this document describes it. Beside it, the service
gains a way to talk: a conversational agent, with a native iPhone app as
its first front end. The design is `docs/agent_design.md`; its section 2
lists her decisions with her words. In short:

- Built on the latest generally available ADK, pinned (M-15 applies to it
  as to models).
- The iPhone app first. A connector inside the Claude app is a stretch
  goal. Android is set aside.
- The owner alone at first.
- Short sittings; voice and typing; the agent may speak first; English.
- Reflections are private to the person and shared with no one.

**What this changes here.** The MVP has one job and no web service (§4).
The agent adds one always-on service that the app calls. That is a new
component, not a change to the job.

**What does not change.** Every promise in §7 that concerns his words and
the verses holds in conversation as it does in a lesson: verses are
copied from the canon and never pass through a model (M-5); his words
come only from stored clips, with a link to the moment (M-6, M-7);
anything written for the answer is labelled, and anything presented as
his point is confirmed by the judge before it is shown (M-8, M-18); no
transcript text, and now no reflection, enters the repository or the logs
(M-13).

**What still needs the owner's yes** (§9.4): the first deployment of the
service, its service account and secrets; anyone but her using it; and
the choices listed as open in `docs/agent_design.md` section 19.

Requirements for the agent are numbered A-n and are added to
`docs/agent_design.md` as each part is built, so that this document
remains the specification of the daily lesson.
