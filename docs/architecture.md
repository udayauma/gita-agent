# Gita Agent: Architecture

A picture of what has been built: what goes in, what comes out, and what a
model writes. This document describes; it does not decide. The requirements
and the reasons behind them are in [`mvp_spec.md`](mvp_spec.md), and where
the two disagree the spec is right and this file is out of date.

**Status on 2026-12-31.** The preparation pipeline has been run in full.
The daily job is deployed as a Cloud Run Job and sends one lesson each
morning at 7:00 AM Eastern from a schedule. What comes next, a
conversational agent with an iPhone app, is proposed in
[`agent_design.md`](agent_design.md) and not built.

## 1. Two halves

The service has two halves.

1. **Preparation**, run once from the operator's machine. Everything
   expensive happens here: transcribing the talks, building the canon of
   verses, grouping clips into lessons.
2. **The daily job**, which only reads what preparation produced and turns
   the next lesson into one email.

In both diagrams, grey is something outside the service, purple is a step
the code performs, and green is stored data.

## 2. Preparation (run once)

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

| Step | Command | What it does |
|---|---|---|
| Transcribe and translate | `gita ingest` | Cuts each talk into two-minute windows with a short overlap and has the transcription model write the Telugu and its English translation. Costs money; a window already done is never paid for twice. |
| Build the canon | `gita canon build` | Downloads the pinned public dataset and stores the verses unchanged. |
| Group clips into lessons | `gita sequence draft` | A model reads each talk in batches of at most fifteen clips and divides each batch into runs of consecutive clips, usually two or three, never more than four. A lesson therefore cannot span the join between two batches. Code checks that every clip is placed exactly once and in order. |
| Embed clips and verses | `gita embed` | Turns each clip and verse into numbers so that a verse close in meaning to a stretch of talk can be found when he names none. |

The lesson sequence is kept in the repository with the pack
(`packs/chaganti-gita-telugu/talk_sequence.json`). It holds clip
identifiers and short editor's notes, never transcript text.

## 3. The daily job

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

The job is one command, `gita deliver`, packaged as a Cloud Run Job. Its
steps:

1. **Pick.** Read the learner's position (a lesson number) and take that
   lesson's clips from the sequence.
2. **Compose.** The writer model condenses his clips and writes the parts
   listed in section 5. The verses he names are looked up in the canon; if
   he names none, no verse is shown.
3. **Check.** Fixed rules in code reject a draft that breaks the lesson's
   shape. The judge model then reads three things. The thought and the
   opening line are compared with his words: a thought it does not confirm
   is rewritten, and if it is never confirmed the question is sent without
   it; an opening line it does not confirm is left out. The question is
   read as a reader would read it, and one the judge cannot follow is
   rewritten.
4. **Send.** One email through Gmail, from an account made only for
   sending lessons. A run that finds a lesson record for today stops without sending. The one gap: if the email goes out but its record cannot be saved, a second run that day could send it again, so the job emails the operator not to rerun it (`mvp_spec.md` §6.3).
5. **Record and advance.** Write the lesson record, then move the position
   forward.
6. **Reviewers.** If the owner has registered reviewers, each is sent a
   welcome (once) and the same lesson, with one line at the top saying it
   comes to them as a reviewer and a note at the foot inviting feedback. One
   who cannot be reached is reported to the owner; the learner's lesson is
   already sent and saved by then.

Before step 1 the job **collects feedback**: it reads unread mail in the
sending account, stores replies from the learner and registered reviewers
in the private bucket against the lesson. A reviewer's reply is not sent
on to the owner. Mail from anyone else is left as it was. If the mailbox
cannot be read, the lesson goes ahead. Each stored reply says who it is
from by name and by a short code made from the address, never by the
address itself.

The same collection also runs **by itself every hour**, at half past
(`gita deliver --collect`, started by a second schedule on the same job).
That run fetches no data, composes nothing, calls no model and sends no
lesson or summary. The owner's own reply is acknowledged: she is
sent a short acknowledgement, once or (if that send fails) not at all, saying which lesson and which part
of it the reply was filed against. The part is found by matching plain
words in the reply, such as "question" or "verse"; no model reads it.

The note at the foot of a reviewer's lesson offers four faces to rate it
by: poor, okay, good and really good, then room for their own words. A
reply that carries exactly one of those faces is stored with that rating.

`gita feedback list` shows the replies not yet dealt with, each beside
the thought and the question that lesson carried, and `gita feedback
done` records that one was dealt with and how. These are for whoever
works on the service. Nothing in a reply changes a lesson, a prompt or a
setting by itself (M-20): a change is proposed in a pull request that
quotes the reply.

On Sundays, after step 6 and whether or not a lesson went out (even when
the lesson could not be prepared at all), the job
sends the owner a **weekly summary** (M-21): for each reviewer, how many
replies came in the last seven days and on which lessons, or that there
were none, and whether a reminder is possible. It is recorded in the
bucket before it is sent, so it goes at most once a Sunday. If it cannot
be built or sent, the job says so in one line and nothing else changes.

A **reminder** (M-22) is not part of the daily run. It goes to one
reviewer only when the owner asks, by running the job with `--remind` and
the person's name. The job first collects feedback from the mailbox, so
a reply that has just arrived counts, then sends that one short note and
no lesson. It refuses if the person replied or was reminded in the last
fourteen days, or if two reminders have gone since their last reply. It
also refuses when it cannot be sure: the mailbox or a stored record could
not be read. Each reminder is recorded in the bucket before it is sent,
so it cannot go twice; one whose sending failed part-way counts as sent
until a person has checked. How many reminders someone has had is counted
from those records each time, not kept as a number that could go stale.
The same rule, in one place in the code (`gita/deliver/followup.py`), tells the
summary what to say.

If a stretch of talk holds no teaching (an invocation, closing
formalities), the job steps past it to the next lesson and does not pad
one out.

## 4. Inputs

| Input | What it is | Where it lives |
|---|---|---|
| His talks | 17 YouTube videos in three series, transcribed as 534 two-minute clips | Private bucket; never in this repository |
| The verses | A public Gita dataset at a pinned version, with the Sivananda translation | Private bucket; rebuilt from the pin |
| The owner's decisions | Prompts, the lesson's shape, the pinned model names | This repository, under `packs/` |

## 5. What a model writes, and what is copied

| Part of the lesson | Where it comes from |
|---|---|
| "From Chaganti garu" | A model condenses his clips for that lesson, and only those clips |
| The verse | Copied exactly from the canon, and shown only when he names one; never generated |
| "What it means" | Written by a model, and labelled as written for this lesson |
| "Today's lesson", the line at the top | Written by a model; shown only if the judge confirms it against his words |
| The thought and the question | Written by a model; the thought is shown only if the judge confirms it, and the question is rewritten if the judge cannot follow it |
| The closing contemplation line | Fixed text, the same every day |
| The link to the talk | Computed from the start time of the lesson's first clip |

The lesson is laid out under three headings: Shravanam (Listening),
Mananam (Reflection) and Nididhyasanam (Contemplation).

## 6. Outputs

| Output | What it is |
|---|---|
| One email a day | The lesson, as plain text and as a formatted message |
| The welcome | One email to each person, sent once, explaining where the Gita comes from and how a lesson is laid out |
| The lesson for reviewers | The same email with a note inviting feedback, to each registered reviewer |
| Stored feedback | Each written reply from the learner or a reviewer, one object per reply |
| The weekly summary | One short email to the owner on Sundays: who replied, on which lessons, who was quiet, and whether a reminder is possible |
| A reminder, on request | One short note to one reviewer, sent only when the owner asks and only if the rules allow it that day |
| One lesson record a day | What was sent, and which clips, verses, model and prompt version produced it. Written once and never changed. |
| A lesson's sources, on request | `gita explain <date>` reads that day's lesson record and prints where it came from: each clip's ID, times, link, Telugu and English, then what was sent. It reads only; it calls no model and writes nothing. |
| The position | A lesson number from 1 to 181, moved forward after each send |

## 7. Models

Every model is named in the pack's manifest and nothing moves to a newer
one by itself.

| Role | Model | Used for |
|---|---|---|
| Transcriber and writer | `gemini-3.8-flash` | Transcribing and translating the talks; grouping clips; composing lessons |
| Judge | `gemini-4-neon` | Confirming the thought and the opening line, and reading the question, before a lesson is sent; scoring lessons in evaluation |
| Embeddings | `gemini-embedding-2` | Matching verses to stretches of talk by meaning (built, but switched off in the daily lesson since 2026-12-31) |

## 8. How quality is checked

Three different things guard a lesson, and they answer different
questions. Tests ask whether the code does what it should. Gates ask
whether today's lesson is fit to send. Evaluation asks whether the models
are still doing as well as they did.

```mermaid
flowchart LR
    change["A change to code<br/>or a prompt"]:::outside --> tests["Tests<br/>every pull request"]:::step
    lesson["Today's lesson<br/>being composed"]:::outside --> gates["Gates<br/>inside the daily job"]:::step
    models["A new model,<br/>or a month passing"]:::outside --> evals["Evaluation<br/>beside the daily job"]:::step
    evals --> baseline[("Reports and baseline<br/>private bucket, evals/")]:::store

    classDef outside fill:#EFEFEF,stroke:#5E5E5E,color:#2C2C2C
    classDef step fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef store fill:#E1F5EE,stroke:#0F6E56,color:#04342C
```

### 8.1 Tests

Deterministic, run on every pull request by GitHub Actions, and never call
a model or the network: every model answer in them is scripted. A pull
request cannot merge while they fail.

| Kind | Where | Count on 2027-01-02 | What it protects |
|---|---|---|---|
| Fidelity tests | `tests/fidelity/` | 60 | The promises the owner holds: verses are copied byte for byte (M-5); his content comes only from stored clips (M-7); generated parts are labelled and validated (M-8); no transcript text is in the repository (M-13). Changing or loosening one needs the owner's decision. |
| Unit tests | `tests/unit/` | 612 | Everything else: ingestion, the canon, grouping, composing, rendering, delivery, the welcome, reviewers and following up with them, evaluation reports and the command line. |

Alongside them the same workflow runs `ruff` (style and common mistakes)
and `mypy` in strict mode (types).

### 8.2 Gates inside the daily job

Checks a lesson passes before it is sent. A prompt asks the model for
something; a gate decides whether it got it.

| Gate | Checked by | If it fails |
|---|---|---|
| Shape: lengths, one question, banned words, no quotation marks | Fixed rules in code | The draft is rewritten, up to three drafts; then the day's lesson fails and the operator is emailed |
| The thought says only what he said | Judge model, against his clips | Rewritten; if never confirmed, the question is sent without a thought |
| The line at the top names what he talks about | Judge model, against his clips | Left out that day |
| The question is plain and follows from the thought | Judge model, reading as a learner would | Rewritten; if none passes, the last valid one is sent |

### 8.3 Evaluation

Evaluation measures the models' work on a fixed set of lessons so that
runs can be compared over time. It sits beside the daily job, not inside
it. `mvp_spec.md` §6.8 is the design; this table is what exists.

| Suite | Question it answers | State on 2026-12-31 |
|---|---|---|
| Faithfulness | Is every sentence of his condensed passage, and the thought, in his clips? | **Built.** `gita eval faithfulness` composes twelve reference lessons again and the judge scores each sentence. Baseline: 99.0% of 204 sentences supported, none unsupported (prompts v3; not yet re-run for v4). Run by hand. |
| Questions | Is the question plain and worth carrying? | **Partly.** The owner's 29 ratings exist and were used to test the question gate. Her reply to lesson 3 (2027-01-02) added a thirtieth, a question the gate had passed; the gate's prompt was tightened to v2 and re-tested against all of them. No suite reports a score yet. |
| Grouping | Is each lesson one complete thought? | **Not built.** The owner has marked boundaries on one of two talks. |
| Transcription | Are the Telugu and the English what he said? | **Not built.** Waits for about ten clips corrected by the owner or her father. |

**Drift.** A run is compared with the saved baseline. A fall of more than
five points, or an unsupported sentence the baseline did not have, is
drift, and with `--notify` the owner is emailed.

**Models.** Every model is pinned by name. `gita models watch` keeps a
copy of the catalogue of available models and reports one that is newly
generally available, or one in use that has disappeared. It never
switches anything.

**A newer model and the transcripts.** A better transcription model could
correct errors in the stored clips, and could also introduce new ones.
The design (`mvp_spec.md` §6.8) is that the transcription suite scores a
candidate model against the corrected reference clips beside the current
one, and the talks are transcribed again only if it is clearly better and
the owner agrees after checking a sample. Lessons already sent are never
changed and keep the transcript version they were made from. None of this
runs yet, because the reference clips do not exist.

**Not yet automatic.** Four triggers in the design are not wired up: the
faithfulness score stored with every sent lesson, the full set on every
change to a prompt or model, the comparison when a new model appears, and
the monthly run. Today each is started by hand.

## 9. Where data lives

| Data | Location | In this repository? |
|---|---|---|
| Code, prompts, manifest, lesson sequence | The repository | Yes |
| Transcript clips | Private bucket, and a git-ignored `data/` folder on the operator's machine | Never |
| Canon and embeddings | Private bucket, and `data/` locally | No; rebuilt when needed |
| Position and lesson records | Private bucket | No |
| Reviewers' addresses, welcome records, feedback, and the record of each weekly summary and reminder | Private bucket (`recipients.json`, `welcome/`, `feedback/`, `summaries/`, `reminders/`) | Never |
| The mail password | Google Secret Manager, readable only by the job's service account | No |

The teacher's words are his. They are kept privately for the owner's study
and never enter this repository, in any branch, because the repository is
public and git history is permanent.

## 10. Keeping this file true

Update this file in the same pull request as any change that alters a
diagram, a table or a model name above. Deployment steps are in
[`deploy/README.md`](../deploy/README.md).
