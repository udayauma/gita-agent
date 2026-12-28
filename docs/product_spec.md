# Gita Agent — Product Specification (v1)

> **2026-12-27:** The scope and architecture being built now are set by
> [`mvp_spec.md`](mvp_spec.md). Where the two disagree, the MVP spec wins.
> This document remains the reference design for the hosted, multi-learner
> version.

| | |
|---|---|
| **Status** | Living document, v1 draft under review. Changes by pull request; see §14. |
| **Owner** | Udaya Pillalamarri |
| **Version** | v1 (private MVP) |
| **Date** | 2026-09-13 |
| **Related** | `docs/content_spec.md`, `docs/technical_spec.md`, `docs/task_plan.md` (to follow) |

---

## 1. Problem

The Bhagavad Gita is worth learning, and many people want to. The barrier is not
interest, it is access. The primary text is Sanskrit. The best teachers explain it
in long, dense discourses, often in a regional language, at a level that assumes
years of grounding. A learner who cannot read Sanskrit and cannot sit through a
ninety-minute Telugu lecture is left with two bad options: give up, or rely on
unattributed quotes on social media with no way to know whether they are accurate.

The cost of not solving this is that people who want to learn simply do not,
and the ones who try absorb a distorted version.

**Who has this problem.** Udaya has it personally. Her father reads Sanskrit and
studies the source texts; she cannot follow when he explains them. The people she
would like to share this with have less time than she does.

## 2. What we are building

A service that sends one short Bhagavad Gita lesson by email every morning, in
plain English, at the learner's pace, with every claim traceable to its source.

Each lesson is built from two layers:

- **The canon.** The verse itself, in Sanskrit, transliteration, and a named
  English translation from the canon dataset (§7.1). Sequenced in order,
  chapter by chapter.
- **The lens.** A teacher's explanation of that verse, drawn from recorded
  discourses that have been transcribed and translated. The default teacher is
  Sri Chaganti Koteswara Rao, whose Telugu discourses are the content Udaya's
  father recommended.

The learner does nothing after signing up. The lesson arrives. Reading it takes
under five minutes.

## 3. Who it is for

**v1 is private.** The only learners are Udaya and people she personally adds.
There is no public signup, no announcement, and no expectation that anyone
outside that circle uses it. The purpose of v1 is to prove that the lessons are
accurate, readable, and reliably delivered, and to build the evaluation habit
before anyone else depends on it.

**v2 opens the door.** External learners, self-serve signup, and the ability to
reply to a lesson and have a conversation about it arrive in v2. v1 is designed
so that v2 attaches without rework, but v1 does not build any of it.

### Personas

| Persona | Who | What they need |
|---|---|---|
| **Learner** | Udaya, and later people like her: curious, busy, no Sanskrit, wants English | A lesson that arrives, is short, is accurate, shows its sources, and links to the original recording and to a longer form for anyone who wants to go deeper |
| **Operator** | Udaya, running the service | Add and remove learners and reviewers, choose content, see that it is working, know what it costs |
| **Reviewer** | People more learned than the learner: Udaya's father first, then others she trusts, such as scholars at the local temple | The same lesson plus the source material behind it, so they can judge whether it is faithful to the verse and to the teacher, and a simple way to say so |

**Reviewer is a role, not a person.** The operator keeps a review list. Anyone on
it receives the *review edition* of each lesson: the learner's lesson followed by
an appendix the learner never sees, with the teacher's original Telugu passage,
the transcript excerpt it was drawn from, and the exact canon record for the
verse. A person can be both a learner and a reviewer.

A reviewer gives feedback by replying to the email. The operator reads the
reply and records it in the fidelity audit log.

**The reviewer role exists only in v1.1, and only over email** (v1.0 renders the review appendix on demand for the operator's own audit, P0-26). It is
retired at v2. What reviewers produce is not retired: every correction and
every lesson they confirm as faithful goes into the fidelity golden set, so
that by v2 their judgment runs automatically as evals on every model or prompt
change (§6.2, model independence). Reviewers stop being people on a list and
become the test suite.

**Timing.** v1.0 sends to Udaya alone. Reviewers and additional learners are
added in v1.1, once gate 1 (§10.1) has been passed and thirty days of clean
delivery have shown the lesson is worth a reviewer's time.

## 4. Goals

1. **Deliver every morning.** A lesson arrives in each learner's inbox at their
   chosen local time, every day, for thirty consecutive days with zero missed or
   duplicated sends.
2. **Be faithful.** Every verse quoted matches the canonical text exactly. Every
   teacher passage is attributable to a specific video and timestamp. A reviewer
   who checks twenty lessons finds no fabricated content.
3. **Be readable.** A learner with no background reads a lesson in under five
   minutes and can say in one sentence what the verse means.
4. **Be sustainable.** Two distinct mechanisms, both required:
   - *Visibility* is built into the service. Every Gemini call's token usage is
     recorded and priced, and the weekly ops digest email (§8.4, P0-24) reports
     spend for the week and month to date. The operator never opens a billing
     console to know what the service cost.
   - *The ceiling* is a GCP budget alert on the project, set by the operator as
     a one-time setup step at an amount well above expected spend. It is a
     backstop against a runaway job between digests, not the primary cost
     view. The amount is $100 per month (open question 5, resolved).
5. **Be honest about sources.** Every lesson names the translator, the teacher,
   and the recording it drew from, so a learner can go deeper on their own.

## 5. Non-goals for v1

| Non-goal | Why not now |
|---|---|
| Replying to a lesson and getting an answer | This is the v2 agent. It needs a conversational runtime, session state, and evaluation infrastructure that v1 does not. |
| Public signup or a landing page | v1 is private by decision. Udaya's website is a separate project and will announce the service when v2 is ready. |
| Channels other than email | Email is the simplest reliable channel for a daily push. SMS is next, then Slack and others. In v2 these matter more than in v1: replying to a text or a Slack message is lower friction than replying to an email, so the interactive mode should meet the learner on the lowest-friction surface they have. v1 builds the channel abstraction two-way so that adding a channel adds both delivery and reply routing. |
| Telugu-language lessons | English is the whole point for the first learner. The Telugu transcript is stored alongside the English translation in the operator's own storage (§7.2), so a Telugu track is possible later without re-ingesting anything. |
| Choosing your own path through the Gita | v1 walks the text in order. Topic-based or question-driven paths are v2 territory. |
| Multiple teachers per learner | One teacher pack per learner keeps the lesson coherent. Blending teachers is a later design question. |
| A web or mobile app | Email is the interface. There is nothing to log in to. In v2 a minimal web surface arrives for self-serve signup, onboarding, and preferences (P2-4, §12), announced from Udaya's website. Even then the lesson and the conversation happen on messaging channels the learner already uses, such as email, SMS, or Slack, not in an app of ours. A full app is not planned for any version. |
| Rendering audio or video | Lessons are text. Links to the source video are included for anyone who wants to listen. |
| Running on any cloud other than Google Cloud | The stack is Gemini on Vertex AI, Cloud Run, Cloud Scheduler, and Cloud Storage. Abstracting all four for AWS or Azure is a large tax for a hypothetical operator. GCP only, by design, in every version (§7.2). |

## 6. The lesson

This is the product. Everything else exists to produce it.

### 6.1 What a lesson contains

Every lesson has the same five parts, in this order.

1. **Where we are.** One line giving position and scale: "Day 14 of about 380 ·
   Chapter 2, Verse 47." It is a position, not a score. There is no percentage
   and no streak, so it reads the same on day one as on day three hundred.
   Lesson one says "Day 1 of about 380 · Chapter 1, Verse 1" and that is
   correct and complete.

   **Chapter openings.** Lesson one, and the first lesson of every chapter,
   adds a short *Where this sits* paragraph directly under this line: what the
   chapter is about, what came before it, and why it begins where it does. For
   lesson one this is the learner's introduction to the text itself: who is
   speaking, to whom, and where; it is chapter 1's opening, not a second
   paragraph. This paragraph is generated once per chapter as part of the
   content pack, reviewed like any other content, and is the same for every
   learner.
2. **The verse.** Sanskrit in Devanagari, then transliteration, then one
   named English translation from the canon (§7.1). Verbatim from the canon
   record, never generated. The translator is named.
3. **What it means.** Two to four plain-English sentences. Generated, but
   constrained to restate the translation and the teacher's explanation. No new
   claims.
4. **From {teacher}.** Labeled with the teacher's honorific from the pack,
   so the default pack reads "From Chaganti garu"; the word "teacher" is
   an internal role name and never appears in a lesson. A short passage,
   roughly 100 to 200 words, of the
   teacher explaining this verse or its idea, translated to English. Paraphrased
   from the transcript, with the video title and a **timestamped link to the
   original YouTube recording** so the learner can hear it in the teacher's
   voice. For sources that have a public address, which is every v1.0 source, the
link is mandatory and a lesson without it is not sent. For source types
without one (§7.2), the lesson names the recording and its timestamp instead.
5. **A question to carry.** One reflective question for the day. Generated.
   Short.

Then a footer: the sources used, a **reaction row** of three tap targets (see
§6.7), a **"read more" link** to the lesson's long-form page (see §6.5), and an
unsubscribe link. Progress is not repeated in the footer; the "Where we are"
line is the single place it appears.

### 6.1.1 Short form and long form

The email is deliberately the short form. It is what a busy learner reads in
five minutes. For the learner who wants to go deeper that day, the lesson
points outward in two ways:

- **To the source.** The timestamped YouTube link in "From {teacher}."
- **To the long form.** A page for the same lesson with the full teacher
  passage in English and Telugu, every transcript segment that touched this
  verse with its timestamp, the neighboring verses, and more than one
  translation. The long form is generated from the same material as the email;
  it is not a different lesson.

In v1.0 the email carries the source link only, and every lesson is minted with
a stable ID and a URL slot so that the long-form page can be attached in v1.1
without changing anything already sent.

### 6.2 What a lesson never does

These rules are the fidelity contract. They are written as absolutes on
purpose: tests are derived from them, the review rules for every pull request
are derived from them, and a lesson that violates any one of them is not sent.
They apply in every version, and they matter most in v2, when learners the
operator has never met are on the list.

**Fidelity**

- Never quotes a verse that is not in the canon dataset. The Sanskrit,
  transliteration, and translation are copied from the canon record, never
  generated, never "corrected."
- Never generates Sanskrit. Every Devanagari or transliterated term in a
  lesson comes from the canon record or from the teacher's transcript.
- Never attributes to the teacher something that is not in a transcript. The
  teacher passage is drawn from the transcript store for a specific video and
  timestamp, or it does not appear.
- Never draws on the model's own knowledge of the Gita or its commentators
  for the teacher section. The model knows the Gita well, and the easiest
  failure is a plausible passage the teacher never said. If the store has
  nothing for a verse, the lesson says so and carries the canon layer only.
- Never guesses when confidence is low. If a transcript segment or its
  translation is uncertain, the lesson omits it, sends with the canon layer,
  and flags the lesson to the operator. Fidelity beats completeness.
- Never presents generated text as a quotation, and never blurs the boundary
  between the teacher's words and generated text. Each part of the lesson is
  labeled. "What it means" and "A question to carry" are generated at send
  time; "Where this sits" is generated once per chapter and reviewed. None
  of them says anything the verse and the teacher passage do not support.
- Never depends on the model for accuracy. The model composes; the canon
  store and the transcript store are the only sources of fact. A more capable
  model produces a better-written lesson under the same rules; it does not
  earn looser rules. Every lesson records the model and prompt version that
  produced it, and a model change is a reviewed change: it passes the same
  fidelity audit as content before it reaches a learner.

**Voice**

- Never gives directive advice. The lesson offers a question, not an
  instruction. No medical, legal, financial, relationship, or political
  guidance, even where the verse seems to invite it.
- Never asserts one interpretation as the only one. Where translations or
  schools differ, the lesson either says so in a sentence or stays with the
  teacher's reading, attributed to the teacher.
- Never proselytizes, ranks traditions, or comments on other religions.
- Never speaks to the learner's personal circumstances. It does not know
  them, and in v1 it must not pretend to.
- Never adapts content automatically from reactions or feedback. Reactions
  inform the operator. Content changes go through review.

**Reach and privacy**

- Never sends to anyone who is not on the list, and never reveals one
  learner's existence, address, progress, or reactions to another.
- Never includes third-party trackers, tracking pixels, or external scripts.
  The only links in a lesson are the source recording on YouTube, the
  long-form page, the reaction row, and unsubscribe. All but the recording are
  first-party.
- Never sends outside the learner's configured delivery window.
- Never sends anything outside the fixed list of message types, per
  audience. To a learner: the welcome email, the daily verse lesson, the
  story-track lesson if opted in (v1.1), a correction note when one is
  needed (v1.1), and the unsubscribe confirmation. To a reviewer (v1.1): the
  reviewer welcome and the review edition. To the operator: the same-day
  failure notification and the weekly ops digest. Nothing else, ever: no
  promotions, no re-engagement messages, no surveys beyond the reaction row.

**Delivery and immutability**

- Never exceeds roughly 400 words in the body. If the teacher's material is
  rich, the lesson links to it rather than growing.
- Never sends twice for the same day, and never skips a day silently. If
  delivery fails, the operator is told and the learner's progress does not
  advance.
- Never changes a lesson after it is sent. Corrections go into the content
  pack for learners who have not reached that lesson yet. If a lesson that
  was already sent had a material error, the fix is a short correction note
  the next morning, never a silent edit and never a resend.

**Reserved for v2.** When learners can reply, the agent is not a counselor.
If a learner brings distress into the conversation, the agent responds with
care and points to a person. The v2 spec defines this before any external
learner is added; it is listed here so that it is not forgotten.

### 6.3 Pace and sequence

The unit of a lesson is **one idea**, which is one verse or a small run of
consecutive verses that form a single thought. The Gita has 700 verses, so one
verse a day would take almost two years, and many verses only make sense in
pairs or triples. Grouping by idea yields roughly 350 to 400 lessons, about a
year at one a day. That number is an outcome of the grouping rules, not a
target: no verse is ever merged into a neighbor to hit a count (content spec
§3.2).

The grouping is fixed in advance as part of the content pack, not decided each
morning. Two learners on the same pack see the same sequence.

Pace is one lesson per day in v1. It is a per-learner setting so that "every
other day" or "weekdays only" can be added without a schema change.

### 6.4 Tone

**Factual first.** The lesson reports what the verse says and what the
teacher said. It does not embellish, does not add emotional color, and does
not tell the learner how to feel. "What it means" restates; it does not
inspire. The only place the lesson addresses the learner directly is the
closing question, and even there it asks rather than tells.

**Then plain, warm, unhurried.** Warmth comes from plainness and patience, not
from adjectives. The lesson speaks to one person in short sentences. It does
not preach. It does not hedge every sentence. Sanskrit terms appear with their
meaning the first time they are used in a lesson.

**Banned words.** Certain words are what a model reaches for when asked to be
encouraging, and each carries a claim the lesson must not make: that the
learner is being guided somewhere, that a secret is being revealed, that
transformation is on offer. The list has two tiers, defined in the content
spec (§5.5): **hard** words, which carry such a claim and never appear in a
sent lesson (the lesson is regenerated, and blocked only if regeneration
fails), and **soft** words, which mark the same register and are logged and
counted but never block. The hard seed set is *journey, unlock, empower,
transform, awaken, manifest, secret, ancient wisdom, life-changing,
unleash*; *embrace, mindful, elevate, powerful, profound, timeless* and the
filler phrases are soft. The content spec owns the full list; the hard
check is a one-line test, not a judgment call. Words in
this list may still appear inside a quoted translation or the teacher's
translated passage, because those are sources, not generated text.

### 6.5 The long-form page (v1.1 only)

Each lesson has a long-form page, reachable from the "read more" link in the
email footer. It exists for the learner who has time that day, and for
reviewers. It contains:

- The verse record in full: Devanagari, transliteration, word-by-word meaning
  where the canon has it, and every translation cleared for learner display
  (content spec §2.5), each named.
- The neighboring verses, so the idea is seen in context.
- The teacher's full passage on this idea, English and Telugu side by side,
  with a timestamped link for each transcript segment.
- The same reflective question.

**Where it lives.** It is a web page at a stable URL derived from the lesson's
ID, served from the operator's own deployment. It is static HTML, generated at
the same time as the email from the same material, and it never changes after
publication. There is no login. In v1.1 it is hosted with the service; when
Udaya's website exists the pages can move there and the original URLs
redirect, so links in lessons already sent keep working.

**Who can see it: only the recipient.** The long form contains the teacher's
full passage, and §7.2 commits this project to never redistributing a
teacher's work. So the page is private to the person the lesson was sent to,
not merely unlisted:

- The "read more" link carries a signed token for that lesson and that
  recipient, the same mechanism as the reaction row (§6.7). The page is served
  only when the token is valid. The token is the credential: the page opens
  for whoever holds the link, which in practice is the recipient, and
  forwarding the email forwards access. There is no account to check
  against, by design. This is accepted for a private v1 whose recipients
  are people the operator knows, and it is one more reason the page is
  retired at v2 (below).
- There is no unsigned URL for a page, no index page, and no listing of
  lessons.
- Every page instructs search engines not to index it, as a second layer.
- Tokens are revoked when the learner unsubscribes.

This is authentication without an account: the email itself is the
credential, which is the right level for a private v1.

**Long-form pages exist only in v1.** They are a v1.1 feature and are retired
at v2 launch. At that point no new pages are generated, existing pages are
taken down, and the "read more" link is dropped from the lesson. The long form
survives as something the agent offers in conversation: "Would you like
{teacher_honorific}'s full passage on this verse, in English and the original
Telugu, with the source?" It is provided only to the enrolled learner who asks, on the
channel they are using, adapted to that channel's length. The teacher's words
are shared one-to-one, on request, the way a tutor reads a passage aloud,
never published at a URL.

### 6.6 The review edition (v1.1 only, email only)

| Version | Reviewers |
|---|---|
| v1.0 | None. Udaya is the only learner and does her own checking, using the same review appendix rendered on demand for any lesson (P0-26). |
| v1.1 | Reviewers added by the operator receive the review edition by email. |
| v2 | Retired. The review edition is no longer produced. The golden set built from v1 reviewer feedback runs as automated evals instead. |

**The reviewer is told, every time.** A review edition opens with a short
banner above the lesson, before anything else: "You are receiving this as a
reviewer. Below is the lesson exactly as a learner sees it, followed by the
source material it was built from. If anything is unfaithful to the verse or
to what {teacher_name} said, reply to this email and say so. If it is fine,
you need not reply." The banner names the pack and the teacher by name so
the reviewer knows whose words they are judging (exact text: content spec
§7.4).

Reviewers also receive a **reviewer welcome email** when the operator adds
them (§8.5), which explains the role once, in full.

Below the banner, reviewers receive the learner's lesson unchanged, followed
by a clearly marked appendix:

- The teacher's original Telugu passage that "From {teacher}" was drawn from,
  and the English translation the service produced, verbatim.
- The transcript segments used, each with video ID and timestamp.
- The exact canon record for the verse, including the translator's name and
  the dataset version.
- A one-line instruction: reply to this email with anything that is wrong.

The review edition is a rendering option on the same lesson, not a separate
lesson. Nothing in the appendix is generated; it is the raw material.

**How reviewers give feedback.** There is exactly one mechanism:

1. The reviewer replies to the review-edition email in plain language. No
   form, no account, no reaction row on the review edition. Silence means no
   objection.
2. The operator reads the reply and records it in the fidelity audit log
   against the lesson ID: what was wrong, which part of the lesson, and the
   correction if there is one. Lessons a reviewer explicitly confirms as
   faithful are recorded too.
3. Corrections go into the content pack for learners who have not yet
   reached that lesson. Lessons already sent are never edited (§6.2).
4. The audit log is machine-readable and is the source of the fidelity
   golden set (P2-2). Nothing about reviewer feedback is automated in v1 or
   v1.1; the operator is the loop.

### 6.7 Learner feedback in v1

Every lesson email ends with a **reaction row**: three tap targets, each one
link. The default labels are *Got it*, *Unclear*, and *Loved it*. Three is
deliberate: enough to distinguish "worked", "did not work", and "worth more
of", and few enough that a weekly digest can show them per lesson without
becoming noise.

- Tapping a reaction records it against the lesson and the learner, then shows
  a one-line thank-you page. That page offers an optional single text box for
  one more sentence. Nothing else is asked.
- Each link carries a signed, single-purpose token identifying the lesson and
  learner. No email address or learner identifier appears in any URL.
- A learner can change their reaction by tapping another; the latest wins.
- Free-form feedback beyond one sentence is a plain email reply, read by the
  operator, the same path reviewers use.
- Reactions and any one-sentence notes appear in the weekly ops digest per
  lesson, so the operator sees which lessons landed and which confused.

The reaction endpoint and the unsubscribe endpoint are the same small web
surface; both receive a signed link and record an event. This is the only web
surface in v1.0; the v1.1 long-form page (§6.5) is served from the same one.

The reaction row is channel-neutral in design: on SMS in v2 it becomes "reply
1, 2, or 3", and in Slack it becomes emoji reactions on the message, routed
through the same two-way channel abstraction (P2-3).

## 7. Content

### 7.1 Canon

The Bhagavad Gita text, transliteration, translations, and verse metadata come
from the open `gita/gita` dataset on GitHub (Unlicense), the same data behind
bhagavadgita.io: 18 chapters, 701 verse records, and five English
translations by named translators.

**Pinned, not frozen.** The canon is loaded from a specific upstream commit,
recorded by hash, into the service's own store and versioned there. A lesson
always names the canon version it was built from. Upstream changes are picked
up deliberately, never silently:

- Upstream is close to static. Its main branch has not changed since January
  2023 (checked 2026-09-12); unmerged feature branches exist for new
  translations and languages.
- The ops digest reports, once a month, whether upstream main has moved past
  the pinned commit.
- Upgrading the pin is an operator action. It runs a canon diff that lists
  every verse record that would change and every lesson in the pack that
  depends on one, and it goes through the same review as content. Lessons
  already sent are unaffected (§6.2, immutability).

**Which translation text is used.** The dataset's current
`data/translation.json` is not the translators' text. In January 2023 every
English entry was rewritten by an OpenAI model (text-davinci-003) with a
"fix grammar" prompt; all 3,505 English entries changed, including
modernizing "thy" to "your" and rewording sentences. The originals are
preserved in the dataset at `archive/translation_old.json`. This service loads
the **originals** and never the rewritten file. Attributing a machine-edited
sentence to Swami Sivananda would be exactly the misattribution §6.2 forbids.
The loader strips the leading verse-number prefix present in the original
records, trims surrounding whitespace, and does nothing else to the text.

**Why this dataset, and what else exists.** `gita/gita` was chosen as the
structural spine because it is the only open source found with all of:
verse-level JSON, Devanagari, IAST transliteration, word meanings, chapter
metadata, and several named English translations, under a permissive license.
A survey on 2026-09-12 found no better spine, but it found better
*translation* sources, and the canon is therefore layered: the Sanskrit,
transliteration, and word meanings come from the spine; each English
translation is a separate record with its own provenance and rights status,
whichever source it came from. The alternatives and their trade-offs are
recorded in the content spec. In brief: `vedicscriptures/bhagavad-gita` has
the same lineage with 22 text commentators, but it is GPL-3.0, so vendoring it
would put copyleft files in this repository, and, more importantly, several of
its commentaries (Prabhupada, Chinmayananda, modern translations of the
classical commentators) are copyrighted by their publishers, which no
repository license can override; its marginal value here is low because this
product's lens is spoken discourse, not text commentary; Wikisource carries three verified public-domain
translations (Telang 1882, Arnold 1885, Besant 1895) under CC BY-SA; GRETIL
carries a scholarly Sanskrit e-text derived from the critical edition with no
stated reuse terms; Gita Supersite (IIT Kanpur) is the academic origin of
most of these but publishes no license.

**Translator rights are not uniform.** The dataset is Unlicense, but that
covers the compilation, not the translators' copyright. Of the five English
translators, Shri Purohit Swami (1935) and Swami Sivananda (1942) are the
oldest and the safest to treat as public domain; Swami Gambirananda, Swami
Adidevananda, and Dr. S. Sankaranarayan are late-twentieth-century
publications whose rights likely remain with their publishers. For a private
v1 this is not a blocker. Before v2 sends lessons to the public, the default
translation must be one whose status is confirmed. The content spec names the
default and records the reasoning; this is open question 6.

### 7.2 Teacher content packs

A **pack** is a named set of sources by one teacher, plus the transcripts and
translations the service produces from them, plus the reviewed artifacts
that ship with it in the repository: the lesson sequence, chapter openings,
primer, banned-word list, and prompts (content spec §4.1). Packs are the
"bring your own content" mechanism.

**Source types.** A pack lists one or more sources, each with a type. The pack
format and the transcript store are source-agnostic from v1.0: a stored
segment holds text, language, timestamps, and a reference to its source, and
neither the store nor the lesson depends on where the segment came from.
Only the ingestion step is per type, and v1.0 implements exactly one.

| Source type | Example | How it is ingested | Version |
|---|---|---|---|
| Public YouTube playlist or video | The default teacher's playlists | Sent to the model directly from the URL, in windows | **v1.0, the only type implemented** |
| Audio or video files the operator owns | Recordings in the operator's own cloud storage | Same model call with the file instead of the URL | P1 |
| Podcast feed | An RSS feed of discourses | Feed poll, then the file path above | P2 |
| Text | A transcript, PDF, or book the operator has rights to | No transcription; chunked and stored directly | P2 |
| Other video hosts, unlisted or private videos | Vimeo, a teacher's private upload | Not planned; depends on each host's access rules | Not planned |

The "listen to the source" link in a lesson (§6.1) is mandatory for YouTube
sources and optional for source types that have no public address.

**Rights travel with the pack, and the warning is explicit.** Every manifest
carries a one-line attestation that the person adding it has the right to use
the listed content for this purpose. The service will not ingest a pack
without it, and it never verifies it. That second fact is stated to the
person, in plain words, at the moment they add content, in every version:

> This service does not verify your right to use the content you add. By
> adding it you confirm that you hold that right. Generated transcripts and
> lessons will be delivered to whoever you enroll, so treat this as
> publishing.

In v1 the warning appears in the operator documentation and in the
ingestion command's output when a new pack is registered. In v2, adding
content is still an operator action (see "Who may bring content" below), and
any operator-facing surface that accepts a pack shows the same warning and
requires acknowledgment before the content is accepted. The wording is fixed in the
content spec so that every surface says the same thing. "Bring your own
content" means your own, and the service says so out loud.

**The repository ships manifests and reviewed artifacts, never teacher
content.** A manifest lists the playlist and video IDs and describes the
pack; the artifacts are the operator's own writing over the public canon.
The transcripts and translations are generated by the operator's own
deployment into the operator's own storage. The teacher's work is never
redistributed by this project.

**Whose cloud.** Two roles must not be confused here:

- A **learner** needs no cloud account, no install, and no setup. They give
  an email address and receive lessons from a deployment that someone else
  runs. This is true in every version, including external learners in v2,
  who are learners on the operator's deployment.
- An **operator** runs a deployment, and that requires a Google Cloud
  project. The service is built on GCP only, by design: Gemini on Vertex AI,
  Cloud Run, Cloud Scheduler, and Cloud Storage. There is no AWS or Azure
  option and none is planned; supporting them would mean abstracting the
  model provider, the job runner, the scheduler, and storage for a
  hypothetical. The setup guide tells a prospective operator, before anything
  else, that a GCP project with billing is a prerequisite. In v1 there is one
  operator.

**Operator identity.** Every message the service sends is sent as the
operator: the welcome, the lessons, the correction notes, the unsubscribe
confirmation, the review editions, and the ops digest. Learners and
reviewers see a person, not a service. In v1.0 and v1.1 the operator is
Udaya and the identity is her own Google account address. In v2 the operator
identity is whatever the person running the deployment configures, and it is
a required setup step.

**Who may bring content.** In v1, only the operator adds packs, into their
own project. In v2, learners on the hosted deployment do **not** add their
own content: doing so would place a stranger's content, cost, and rights
exposure on the operator's project. Bring-your-own content in v2 remains an
operator capability, which any person can obtain by running their own
deployment from this repository. Whether a hosted learner may ever add
content is a later decision with its own spec.

**Where generated content lives.** The Telugu transcript and the English
translation are produced together and stored together, one record per video
segment, in cloud storage owned by the operator's own project. That store is
the system of record. A chunked, embedded copy of the English goes into the
vector index so that lesson composition can find the teacher's passage for a
verse; the index is derived data and can be rebuilt from the store. The exact
layout and schema are defined in the technical spec.

### 7.3 Defaults are mandatory

If an operator configures nothing, the service works. The defaults are:

| Layer | Default |
|---|---|
| Canon | `gita/gita` dataset, pinned version |
| Teacher pack | Sri Chaganti Koteswara Rao: the three Bhagavad Gita series (17 videos, 17.5 h) and the "Sampoorna Srimad Bhagavatam" series (40 videos, 68 h), see §7.4 |
| Translation | Swami Sivananda's, from the original translator text (§7.1), named in every lesson. Confirmed for v1 on 2026-09-13 (content spec §2.6); open question 6 governs v2 public use |
| Pace | One lesson per day |
| Delivery time | 07:00 in the learner's timezone |
| Channel | The channel matching the contact the learner provided. In v1 that is always email, because the operator adds learners by email address. |

A learner added with only an email address and a timezone receives a correct,
complete lesson the next morning. This is a hard requirement, not a convenience.

**Defaults across versions.** Canon, teacher pack, translation, pace, and
delivery time have the same defaults in every version. Only the channel
default changes shape in v2: a learner who signs up with a phone number
defaults to SMS, one who connects Slack defaults to Slack, and one who
provides more than one contact chooses at signup, with email as the
tie-break. Whatever the channel, a learner who provides nothing beyond a
contact and a timezone still receives a complete lesson using every other
default.

### 7.4 The default teacher's series

The default teacher pack contains Sri Chaganti Koteswara Rao's Gita
discourses, all three series the channel carries, and his Bhagavatam series,
all recommended by Udaya's father, and all part of v1:

| Series | Size | What it is | Role in lessons |
|---|---|---|---|
| Bhagavad Gita | 8 videos, 8.5 h | Discourse on the Gita itself | Primary lens for verse lessons. Ingested first. |
| Bhagavad Gita Bhakti Yogam | 8 videos, 7.1 h | Discourse centred on chapter 12, the yoga of devotion | Primary lens; ingested second |
| Geeta Vaibhavam | 1 video, 1.9 h | A single discourse on the glory of the Gita | Primary lens; ingested third |
| Sampoorna Srimad Bhagavatam | 40 videos, 68 h | Discourse on the Bhagavata Purana: Krishna's life and the devotional stories | Secondary lens for verse lessons from v1.0; its own story track from v1.1 |

**v1.0: all four series are ingested, and verse lessons retrieve across all of them.**
When a verse lesson looks for its "From {teacher}" passage, it searches the whole pack.
The three Gita series are searched together as the primary lens. The
Bhagavatam discourses speak constantly about karma, devotion, and Krishna, so
for some verses the most relevant passage will come from there.
The lesson names the series, video, and timestamp it drew from, as always.
Where no passage in any series is relevant enough, the retrieval threshold
does not select one, and the lesson carries the canon layer only (§6.2). The
Bhagavatam is never forced onto a verse it does not speak to.

**v1.1: the story track.** A second lesson type walks the Bhagavatam in order,
one episode at a time, not anchored to a verse: where we are in the series,
the teacher's passage in English, what it means, a question. It uses the same
pipeline, the same fidelity rules, and a different template. Sixty-eight
hours is expected to be roughly four hundred episodes; the count is an
outcome of cutting at story boundaries, never a target (content spec §6.1).
The story track is a **daily second
track, opt-in, off by default, delivered as its own email** at the learner's
delivery time, so a learner can read the verse in the morning and the story
whenever suits them. The two tracks keep separate progress. Composition cost
is a fraction of a cent per lesson; the constraint is the learner's
attention, which is why it is opt-in. Ingestion of the full series happens
in v1.0 regardless, so the story track is a template and a schedule, not new
content work.

## 8. User journeys

### 8.1 Operator adds a learner (v1.0 onward)

1. The operator adds a learner with, at minimum, an email address and a
   timezone. Optional: name, delivery time, pace, pack, and, from v1.1, the
   story-track opt-in.
2. The learner receives a **welcome email** the same day. It has two parts:
   - **A primer**, two or three short paragraphs, orienting the learner in
     Hinduism before the first lesson arrives: the Vedas as the root, the
     Upanishads as their philosophical core, the Mahabharata as the epic, and
     the Gita as the conversation inside it that distils the whole. It names
     Hinduism plainly rather than hedging with "the tradition." It should
     say plainly that Hinduism is vast and deep, that this service walks
     one text slowly, and that depth comes from the daily habit rather than
     from any single lesson. The primer is written once as part of the
     content pack, reviewed like any other content, and is the same for every
     learner.
   - **The mechanics**: what will arrive, when, from whom, how long it takes to
     read, how to stop, and the date of the first lesson.
3. At the next delivery time after the welcome, lesson one arrives.

Adding a learner is a configuration change made by the operator, not a form. In
v1 there is exactly one operator.

### 8.2 The daily lesson (v1.0 onward)

1. At the learner's delivery time, the next lesson in the sequence is composed
   and sent.
2. The learner reads it. Nothing is required of them, though the source link
   and, from v1.1, the "read more" link are there.
3. If they choose, the learner taps one of the three reactions in the footer
   (§6.7). A thank-you page confirms it and offers a box for one sentence
   more. Reactions are optional; most days a learner will not react, and that
   is fine.
4. The learner's progress advances by one, whether or not they reacted.

If a lesson cannot be sent, it is retried within the hour. If it still fails,
the operator is notified, and the learner's progress does not advance, so the
same lesson is sent the next day rather than skipped.

### 8.3 Learner stops (v1.0 onward)

Every email carries an unsubscribe link. Confirming it, with one click on
the confirm page or through the mail client's one-click unsubscribe, stops
delivery immediately, sends one confirmation, and preserves the learner's
progress in case they return. No further email is sent for any reason.

### 8.4 Operator checks on the service (v1.0 onward)

Once a week the operator receives an **ops digest** email: lessons sent and to
whom, failures, reactions and one-sentence notes per lesson, lessons that
went out canon-only and why, lessons that leaned on a medium-confidence
passage, banned-word retries and blocks, new videos ingested with their
transcription quality, tokens used, estimated spend for the week and month
to date, and, once a month, whether the canon's upstream has moved past the
pinned commit (§7.1). The exact contents are P0-24. This is the primary operational surface in v1. There is no dashboard.

Failures do not wait for the digest: a send that fails after retry produces
an operator notification the same day (P0-3). The digest is the weekly
roll-up, not the alarm.

### 8.5 Reviewer receives and answers (v1.1 only, email only)

1. The operator adds a reviewer with an email address and the learner they
   shadow. A reviewer is not required to be a learner; they receive the
   review edition when the shadowed learner receives the lesson, so they
   need no timezone or delivery time of their own. Email is the only channel for reviewers; the role does not
   extend to SMS or Slack and is retired at v2.
2. The reviewer receives a **reviewer welcome email** the same day. It says,
   in plain terms: you have been asked to review daily Bhagavad Gita lessons
   for accuracy; each morning you will receive the lesson as a learner sees
   it plus the source material behind it; your job is to judge whether the
   lesson is faithful to the verse and to the teacher, not whether you agree
   with the teacher; reply to any email to give feedback; no reply means no
   objection; here is how to stop. It names the operator, the pack, and the
   teacher.
3. Each morning the reviewer receives the review edition of that day's lesson.
   A reviewer **shadows one named learner**: they receive the review edition
   of whatever lesson that learner receives, at the same time, so their
   position is that learner's position. The default shadowed learner is the
   operator's own learner record. Every review edition opens with the
   reviewer banner (§6.6).
4. If something is wrong, the reviewer replies to the email in plain language.
   No form, no account.
5. The operator reads the reply and records it in the fidelity audit log, with
   the lesson ID. If the lesson needs correcting, the correction goes into the
   content pack so that the next learner to reach that lesson gets the fixed
   version.

**Feedback is evidence, not a verdict.** Reviewers are more learned than the
learner, and they are also people; a reply can be mistaken. A correction is
applied only when the operator has verified it against a source. The review
edition exists so that this is always possible: the Telugu passage, the
transcript segments with timestamps, and the canon record are right there.

| Kind of feedback | Example | How it is checked | If verified | If not |
|---|---|---|---|---|
| Fidelity claim | "The lesson says the teacher said X; he said Y." | Read the transcript at the timestamp; listen to the recording if the transcript is unclear. | Correct the pack for future learners. | Log it; leave the lesson. |
| Translation claim | "This Telugu phrase means Z, not what the lesson says." | Listen at the timestamp. If still unsure, ask a second reviewer; two independent reviewers agreeing is strong evidence, one is a prompt to look. | Correct the translation record and the pack. | Log it; leave the lesson. |
| Interpretive disagreement | "I think the verse means something else." | None needed. The lesson reports the teacher's reading, not the reviewer's. | n/a | Log as commentary; change nothing. |

Every audit-log entry records the claim, the source checked, the decision,
and who decided. This is what makes the golden set (P2-2) trustworthy: it
holds verified corrections, not opinions.

**Ask narrow questions.** The review edition asks specific, answerable
questions rather than "any feedback?": "Is this passage what the teacher said
at 12:34?" and "Does the English match the Telugu above?" A reviewer who is
elderly or busy gives better answers to a question with a yes or no in it.

Reviewers can stop the same way learners do, with the unsubscribe link.

### 8.6 New teacher content appears (v1.0 onward)

Once a week, the service checks each configured playlist for videos it has not
yet processed, processes them, and mentions them in the next ops digest. No
operator action is needed. Already-processed videos are never reprocessed.

### 8.7 v2 journeys (sketch)

These are listed here so that the v2 journeys sit next to the v1 ones. Each
gets its full treatment in the v2 spec.

- **Self-serve signup.** A person arrives from Udaya's website, gives a
  contact (email, phone, or Slack) and a timezone, sees the defaults, and
  confirms. They receive the welcome email with the primer, then lesson one.
  No operator involvement.
- **Reply and converse.** A learner replies to a lesson on the channel it
  arrived on. The agent answers from the canon and transcript stores, cites
  the verse and the teacher's passage, and offers the full passage if asked.
  The thread is keyed by the lesson ID.
- **Preferences in conversation.** "Pause for two weeks," "send at 6 instead,"
  "turn on the stories," "stop." The agent confirms and applies. No settings
  page is needed, though one exists.
- **Story track opt-in.** Offered once in the welcome flow and available any
  time by asking. Off by default.
- **Reviewer journeys do not exist in v2.** Their judgment runs as evals.

## 9. Requirements

Every requirement cites the section it comes from. Acceptance criteria are
written so that a test can be derived from each one. A requirement with no
acceptance criterion is not a requirement.

### P0 — v1.0 does not ship without these

**Delivery**

| ID | Requirement | Acceptance criteria |
|---|---|---|
| P0-1 | Daily lesson delivery by email at the learner's local time, sent as the operator identity (§8.2, §6.2 reach, §7.2) | Given an active learner with delivery time 07:00 Asia/Kolkata, when 07:00 IST arrives, then a lesson email is sent within 5 minutes from the configured sender (within 10 minutes if one scheduled run is missed; technical spec §8.2). When the day's send has already succeeded, no second email is sent that day. No lesson email is ever sent outside the learner's configured window; the welcome and the unsubscribe confirmation are sent when triggered. |
| P0-2 | Sequential progress per learner, following the pack's fixed sequence (§6.3, §8.2) | Two learners on the same pack at different start dates each receive the identical sequence from lesson 1. Progress is stored per learner and survives restarts. The sequence is a pack artifact, not computed per send. |
| P0-3 | Failure visibility and no silent skips (§8.2, §6.2 delivery) | A failed send is retried at least once within the hour. A send that still fails produces an operator notification the same day, and the learner's progress does not advance, so the same lesson is sent next day. |
| P0-4 | Unsubscribe (§8.3, §6.5) | Every email has an unsubscribe link. Confirming it (one click on the confirm page, or the mail client's one-click unsubscribe) stops all future email within one minute, sends exactly one confirmation, preserves progress, and revokes every signed token issued to that learner. |
| P0-5 | Welcome email with primer (§8.1) | A newly added learner receives a welcome email before their first lesson. It opens with a one-line greeting using the learner's name when known, then the primer (Vedas, Upanishads, Mahabharata, Gita, and why the Gita is read a little every day) in no more than three short paragraphs, then the mechanics. The primer does not use the word "teacher"; the explanation is described as a passage with a link to its source. The primer is pack content, identical for every learner. |
| P0-6 | Fixed list of message types per audience (§6.2 reach) | In v1.0 the service can send, to a learner: welcome, daily verse lesson, unsubscribe confirmation; to the operator: failure notification, weekly ops digest. v1.1 adds the correction note, the story-track lesson, the reviewer welcome, and the review edition. Every outbound message carries a type from this list; any other type is a test failure. |

**The lesson**

| ID | Requirement | Acceptance criteria |
|---|---|---|
| P0-7 | Verse lesson structure (§6.1) | Every verse lesson contains, in order: "Where we are" as position and scale with no percentage or streak; the verse; "What it means"; "From {teacher}"; "A question to carry"; then a footer with sources, reaction row, and unsubscribe. A lesson missing any part is not sent and is reported. |
| P0-8 | Chapter openings (§6.1) | Lesson one and the first lesson of every chapter carry the "Where this sits" paragraph from the pack. Any other lesson does not. |
| P0-9 | Verse fidelity (§6.2 fidelity, §7.1) | The Sanskrit, transliteration, and translation in a lesson are byte-identical to the canon store record, and the translation is from the original translator text, never the machine-edited file. The translator and canon version are named in the footer. |
| P0-10 | Teacher attribution and source link (§6.2, §6.1, §7.4) | Every "From {teacher}" passage cites a series, video ID, and timestamp at which the transcript store contains the source material, and carries a timestamped link to the public recording. A lesson without the link is not sent. |
| P0-11 | Retrieval-only teacher content with canon fallback (§6.2 fidelity, §7.4) | The teacher passage is drawn from the transcript store by retrieval across the whole pack. If no segment clears the relevance threshold, or the best segment's confidence is low, the lesson is sent with the canon layer only, says so, and is flagged to the operator. No teacher content is ever produced from model knowledge; a test that removes the transcript store must yield canon-only lessons, never a teacher passage. |
| P0-12 | Generated text is labeled and bounded (§6.2 fidelity, §6.4) | "Where this sits," "What it means," and "A question to carry" are the only generated parts. They are labeled as such, contain no quotation marks around generated text, and contain no hard-tier banned word after regeneration (soft-tier hits are logged, never block; content spec §5.5). The body is at most roughly 400 words. |
| P0-13 | Provenance on every lesson (§6.2 model independence, §7.1) | Every lesson record stores the model ID, prompt version, canon commit hash, and pack version that produced it. A model or prompt change cannot reach a learner without a recorded fidelity audit: against the golden set once it exists (v1.1 onward), and against the operator's self-audit sample before then. |
| P0-14 | Stable lesson ID (§6.1.1, §12.1) | Every lesson is minted with a permanent, random, unguessable ID before it is sent, carried in the email headers, and never reused. |
| P0-15 | Immutability (§6.2 delivery) | A lesson record is never modified after send. Corrections are applied to the pack and reach only learners who have not yet received that lesson. |

**Feedback and privacy**

| ID | Requirement | Acceptance criteria |
|---|---|---|
| P0-16 | Reaction row (§6.7) | Every lesson email to a learner has exactly three reaction links; the review edition (v1.1) carries none. Tapping one records the reaction for that lesson and learner within one minute and shows a thank-you page with an optional one-sentence box. The latest reaction wins. |
| P0-17 | No learner data in links, no third-party tracking (§6.7, §6.2 reach) | Every link the service issues carries a signed, single-purpose token; no email address or learner identifier appears in any URL. Lesson emails contain no tracking pixels, external scripts, or third-party links other than the source recording. |
| P0-18 | Learner isolation (§6.2 reach) | No lesson, page, or digest ever exposes one learner's existence, address, progress, or reactions to another learner. |

**Content and ingestion**

| ID | Requirement | Acceptance criteria |
|---|---|---|
| P0-19 | Canon loaded from a pinned commit, originals only (§7.1) | The canon store is built from a recorded `gita/gita` commit hash, using the English entries of `archive/translation_old.json` with the verse-number prefix stripped and surrounding whitespace trimmed, and no other change. Loading the same commit twice yields byte-identical stores. |
| P0-20 | Pack ingestion from public YouTube sources with rights attestation (§7.2) | Given a pack manifest with the attestation, ingestion transcribes and translates every video, stores each segment with text in both languages, timestamps, and its source reference, and marks the video complete. Running ingestion again processes nothing. A manifest without the attestation is refused, and the unverified-rights warning is printed when a pack is registered. |
| P0-21 | All default series ingested (§7.4, §7.3) | With no configuration, the default pack ingests the three Gita series first, in the order listed in §7.4, then the Sampoorna Srimad Bhagavatam series, and verse-lesson retrieval spans all of them. |
| P0-22 | Mandatory defaults (§7.3) | A learner configured with only an email address and a timezone receives a complete, correct lesson the next morning using the default canon, pack, translation, pace, and delivery time. |
| P0-23 | Weekly content poll (§8.6) | Once a week each configured source is checked for videos not yet processed; new ones are ingested with the same idempotency; nothing already complete is reprocessed. |

**Operations**

| ID | Requirement | Acceptance criteria |
|---|---|---|
| P0-24 | Weekly ops digest (§8.4, §4 goal 4, §7.1, content spec §4.4, §4.6, §5.5) | Every week the operator receives one email with: lessons sent per learner; failures; reactions and one-sentence notes per lesson; canon-only lessons with their reason codes; lessons that used a medium-confidence passage; banned-word regenerations and blocks, and soft-word counts; videos ingested and per-video confidence distribution, with any playlist that grew or shrank; tokens used per model call summed; estimated spend for the week and month to date; and, once a month, whether the canon's upstream has moved past the pinned commit. |
| P0-25 | Per-call cost accounting (§4 goal 4) | Every model call records input and output tokens and is priced from a configurable table; the digest's spend figure is the sum, and a test can reproduce it from the records. |
| P0-26 | Review appendix on demand (§6.6, §10.1) | The operator can render, for any lesson ID, the review appendix: the Telugu passage, the English translation verbatim, the transcript segments with video ID and timestamp, and the canon record. Nothing in it is generated. This is what the v1.0 self-audit uses; the reviewer role that emails it is v1.1. |
| P0-27 | Pack content artifacts are reviewed and versioned (§6.1, §6.3, §8.1) | The lesson sequence (idea grouping), the chapter-opening paragraphs, and the welcome primer are produced once per pack version, stored with the pack, carry a version and a review status, and are identical for every learner. Review status is per chapter; a lesson is composed only when its chapter's sequence and opening are marked reviewed, so the operator can review ahead of the learner rather than all at once. |

### P1 — v1.1

| ID | Requirement | Notes |
|---|---|---|
| P1-1 | Reviewer role and review edition (§3, §6.6, §8.5) | Operator-managed list; email only; reviewer welcome email; banner on every review edition; appendix of raw sources; narrow yes-or-no questions; feedback by email reply, verified against a source before any correction, logged in the machine-readable audit log. Retired at v2. |
| P1-2 | Long-form lesson page (§6.5) | Recipient-signed link in every footer; static; generated with the email; served only with a valid token, which is a bearer credential (forwarding the email forwards access, accepted for private v1); no unsigned URL; not indexed; tokens revoked on unsubscribe. v1 only; taken down at v2 launch. |
| P1-3 | Bhagavatam story track (§7.4) | Daily, opt-in, off by default, its own email, separate progress. Content is already ingested in v1.0; this adds a template, an episode sequence, and a schedule. |
| P1-4 | Additional learners added by the operator (§3 timing) | After gate 1 (§10.1) is passed. |
| P1-5 | Correction note (§6.2 delivery) | Operator-triggered short note sent the next morning to learners who received a lesson with a material error. Never a resend, never an edit. |
| P1-6 | Operator recovery commands | "Resend today's lesson" and "skip to lesson N" for testing and recovery. |
| P1-7 | Per-learner pace options | Weekdays only, every other day. Schema supports it from v1.0. |
| P1-8 | Telugu passage alongside the English in "From {teacher}" | Stored already; a rendering option. |
| P1-9 | Alternate translation per learner | Each translation is its own record with provenance; the lesson names whichever is used. |
| P1-10 | Operator setup guide (§7.2 whose cloud) | States the GCP prerequisite first, the budget-alert step, the operator-identity step, and the rights warning verbatim. |
| P1-11 | Source type: audio or video files the operator owns (§7.2) | Same model call with the file instead of the URL; same segment record. |

### P2 — design for in v1, build in v2

| ID | Requirement | Design constraint on v1 |
|---|---|---|
| P2-1 | Reply to a lesson and converse, on the channel the lesson arrived (§12.1) | Every lesson carries the stable ID (P0-14) and a channel-specific thread reference. Transcript segments are retrievable by verse and by semantic query. |
| P2-2 | Reviewer feedback becomes automated evals (§6.6) | The audit log is machine-readable from day one, keyed by lesson ID, so verified corrections and confirmed-good lessons seed the fidelity golden set that replaces reviewers at v2. |
| P2-3 | SMS, Slack, and other channels, for delivery and replies (§5) | The channel abstraction is two-way from v1.0: each adapter defines outbound send and inbound reply routing keyed by lesson ID. Lesson content is channel-neutral text with a per-channel rendering step; a text-length rendering exists as a design case. |
| P2-4 | Self-serve signup and preferences surface (§5, §8.7) | Learner records carry a status and a consent timestamp from day one. Channel default follows the contact provided (§7.3). |
| P2-5 | Agent offers the full passage in conversation (§6.5) | The long-form content is assembled from the same stored records the v1.1 page uses; nothing is page-specific. |
| P2-6 | Multiple operators (§7.2) | Every record is scoped to an operator ID even though v1 has one. |
| P2-7 | Telugu-language lessons (§5) | The Telugu transcript is stored verbatim next to the English. |
| P2-8 | The agent is not a counselor (§6.2 reserved) | Defined in the v2 spec before any external learner is added. |
| P2-10 | Source types: podcast feed, text (§7.2) | The segment record and the pack manifest are source-agnostic from v1.0; only an ingestion adapter is added. |
| P2-9 | A learner can have their data erased on request (§8.3) | Unsubscribe preserves progress by design; erasure is a separate, explicit act. From v1.0, every record about a learner is reachable and deletable by learner ID, so that v2 can offer erasure without a migration. |

## 10. Success metrics and exit criteria

v1 is private, so the metrics are about reliability and fidelity, not growth.
They are split by version because v1.0 and v1.1 prove different things, and
**both gates must be passed before v2 starts.** Meeting v1.0 alone is not a
signal to begin v2.

### 10.1 v1.0 metrics: one learner, is the machine right?

| Metric | Target | How measured | When |
|---|---|---|---|
| Delivery reliability (P0-1, P0-3) | 30 consecutive days, 0 missed, 0 duplicate sends, 0 sends outside the window | Delivery records | Day 30 |
| Ingestion completeness (P0-20, P0-21) | All three Gita series fully ingested before day 1; the Bhagavatam series fully ingested within the first week; every video has segments in both languages, timestamps, a source reference, and a completion marker | Ops digest and store inspection | Day 1 and day 7 |
| Structural validity (P0-7, P0-8, P0-12) | 100% of sent lessons pass the structure check; 0 hard-tier banned words in sent generated text; soft-tier counts reported; 0 lessons over the length bound | Automated pre-send validation log | Continuous |
| Provenance completeness (P0-13, P0-14) | 100% of lessons carry model ID, prompt version, canon commit, pack version, and a unique lesson ID | Lesson records | Continuous |
| Canon-only fallback rate (P0-11) | Under 20% of lessons fall back to canon-only for lack of a relevant teacher passage; every fallback is flagged | Lesson records, ops digest | Day 30 |
| Self fidelity audit (§6.2) | Udaya checks 20 lessons against the review appendix material: 0 fabricated verses, 0 misattributed teacher passages, at most 1 meaning error | Audit log | Days 15 and 30 |
| Readability (goal 3) | Udaya can state the verse's meaning in one sentence after reading, for at least 18 of 20 audited lessons | Audit log | Days 15 and 30 |
| Reaction signal (P0-16) | At least 4 of 7 lessons each week receive a reaction; every "Unclear" is reviewed within the week | Ops digest | Weekly |
| Cost visibility (P0-24, P0-25) | Weekly digest arrives every week with a spend figure reproducible from call records; monthly total under the $100 ceiling | Ops digest, GCP budget | Weekly, monthly |
| Unsubscribe correctness (P0-4) | A test unsubscribe stops email within one minute, sends one confirmation, revokes tokens, and preserves progress | Manual test | Once, before day 1 |

**Gate 1, v1.0 to v1.1:** every row above met, and no open item in the
fidelity audit. Passing gate 1 permits adding reviewers and more learners. It
does not permit starting v2.

### 10.2 v1.1 metrics: more people, is the content right?

| Metric | Target | How measured | When |
|---|---|---|---|
| Multi-learner reliability (P0-2) | 30 consecutive days across at least 3 learners with different start dates and at least 2 timezones: 0 missed, 0 duplicates, 0 cross-learner leaks | Delivery records | Day 30 of v1.1 |
| Reviewer fidelity audit (P1-1, §8.5) | At least 1 reviewer, 2 preferred; at least 40 lessons reviewed; every fidelity or translation claim verified against a source and logged with a decision; 0 confirmed fabrications | Audit log | Day 30 of v1.1 |
| Reviewer response rate | Reviewers reply, with a yes or a correction, to at least half of the narrow questions asked | Audit log | Weekly |
| Golden set exists (P2-2) | At least 40 lessons in the golden set, each marked confirmed-good or corrected, machine-readable, keyed by lesson ID | Repo | Day 30 of v1.1 |
| Golden set runs (§6.2 model independence) | The fidelity evals run against the golden set on demand and pass on the current model and prompt version | CI | Before gate 2 |
| Long-form privacy (P1-2) | A long-form link opens only with its valid token, tokens are revoked on unsubscribe, and pages are not indexed; the link is a bearer credential and forwarding it forwards access, which is accepted for private v1 | Manual test | Once |
| Story track (P1-3) | At least one learner opts in; 14 consecutive days delivered on its own email with separate progress; same structural validity as verse lessons | Delivery records | Day 14 after opt-in |
| Correction note (P1-5) | Exercised at least once, deliberately, end to end | Manual test | Once |
| Cost at scale | Per-learner monthly cost measured and recorded; total under the ceiling | Ops digest | Monthly |

**Gate 2, v1.1 to v2:** every row in 10.1 still holding, every row in 10.2
met, open question 6 (default translation for public use) resolved with a
confirmed rights status, and the Google personal-project release check
complete so the repository can be public under its license. Passing gate 2 is
the signal to write the v2 spec. It is not a commitment to any v2 date.

### 10.3 What the metrics do not measure

Growth, retention beyond the private circle, and any comparison to other
products. Those are v2 questions, and measuring them in v1 would pull the
design toward them.

## 11. Open questions

| # | Question | Who | Blocking? |
|---|---|---|---|
| 1 | ~~Lesson unit: one verse per day, or one idea (1–3 verses) per day as proposed in §6.3?~~ **Resolved 2026-09-12: one idea per lesson.** How ideas are grouped and reviewed is defined in the content spec. | Udaya | Resolved |
| 2 | ~~Should the Telugu original appear in v1 lessons by default, or stay P1?~~ **Resolved 2026-09-12: no. English only in v1 lessons; the Telugu stays stored and appears only in the review edition (v1.1) and as the P1-8 rendering option.** | Udaya | Resolved |
| 3 | ~~Is Udaya's father willing to be the fidelity reviewer for the audit?~~ **Resolved 2026-09-12: yes. He is the first reviewer in v1.1.** | Udaya | Resolved |
| 4 | ~~Sender identity: which address and domain do lessons come from?~~ **Resolved 2026-09-12, and renamed *operator identity*.** Every message is sent as the operator. In v1.0 and v1.1 the operator is Udaya and lessons come from her own Google account address, which is also the account behind the GCP project. In v2 the operator is whoever runs a deployment, and their identity is a required setup step; the v2 spec decides whether a hosted public deployment needs a dedicated domain, since a personal Gmail address has daily sending limits that a private circle never reaches. The sending mechanism is a technical-spec decision. | Udaya | Resolved |
| 5 | ~~Monthly cost ceiling for the GCP budget alert.~~ **Resolved 2026-09-12: $100 per month on `gita-agent-prod`, with alerts at 50%, 90%, and 100%.** Setting it is an operator setup step (P1-10). | Udaya | Resolved |
| 6 | Default English translation for v2 public use. Sivananda is confirmed for v1. Candidates for v2: Besant (1895, no rights doubt, leading) with Sivananda as alternate; the three later translators are review-appendix only. **Deliberately deferred to the v2 product spec**, to be decided with v1 experience and reviewer feedback in hand. Needs a rights check, not a taste call. | Udaya, v2 spec | Not for v1; yes before v2 |
| 7 | ~~Story track cadence (§7.4): weekend lessons alongside the verse track, or a daily opt-in second track?~~ **Resolved 2026-09-12: a daily second track, opt-in, default off, sent as its own email.** Composition cost is a fraction of a cent per lesson; the constraint is learner attention, hence opt-in. | Udaya | Resolved |

## 12. Phasing

| Phase | Delivers | Proves |
|---|---|---|
| **v1.0** | Ingestion of all default series; canon loaded; lesson composition; email delivery to Udaya; reactions; unsubscribe; ops digest | The lesson is accurate and delivery is reliable. Exit: gate 1 (§10.1) |
| **v1.1** | Reviewer role and review edition; long-form lesson page; Bhagavatam story track; correction note; additional learners added by the operator; other P1 items as chosen | The lesson survives expert review, the service works for more than one person, and a golden set exists. Exit: gate 2 (§10.2), which is the only gate to v2 |
| **v2** | Reply-to-lesson conversation (ADK agent) on low-friction channels: SMS and Slack alongside email; long form offered by the agent in conversation instead of a page link (§6.5); self-serve signup and preferences web surface; public announcement via Udaya's website | The service works for people who do not know the operator, and talking to it is as easy as answering a text |

### 12.1 What carries into v2

The agent is additive. The daily push remains the backbone of the product in
every version, because most learners on most days read the lesson and do not
reply. The agent exists for the days they do.

**Carried unchanged:** the daily verse lesson and the opt-in story track,
with their structure (§6.1), tone (§6.4), and fidelity contract (§6.2); the
canon (§7.1), packs and ingestion (§7.2), defaults (§7.3), and the weekly
content poll (§8.6); per-learner progress, the reaction row (§6.7),
unsubscribe (§8.3), the welcome email with its primer (§8.1), and the ops
digest (§8.4); the stable lesson ID on every message, which is what the agent
threads on.

**Changes shape:** reviewers retire into golden-set evals (§6.6); the
long-form page retires into the agent's offer of the full passage (§6.5);
channels widen from email to SMS and Slack for both delivery and replies
(§5); onboarding moves from operator-added to self-serve with the same
defaults (§7.3).

**What the agent adds**, grounded only in the canon store and the transcript
store, under the same §6.2 rules:

- Answers a question about today's lesson, citing the verse and the
  teacher's passage.
- Provides the full passage, English and Telugu, with its source, on request.
- Explains a term, or steps one verse back or forward, on request.
- Handles preferences in conversation: pause, change delivery time, turn the
  story track on or off, stop.
- Says plainly "I don't have that from this teacher" when the stores hold
  nothing relevant, rather than answering from model memory.
- Is not a counselor (§6.2, reserved for v2).

### 12.2 The v2 product spec

v2 gets its own product specification, `docs/product_spec_v2.md`, written
after gate 2 (§10.2) is passed and reviewed section by section the way this
document was. It does not exist yet, on purpose: it should be written with
thirty days of v1.1 evidence in hand, not before.

What this document holds about v2, and why it stays here:

- **Constraints on v1's design** (the P2 rows in §9, the two-way channel
  abstraction, the stable lesson ID, operator scoping, consent timestamps).
  These are v1 requirements. They exist so v2 can attach without migration,
  and they are tested in v1.
- **Sketches** (§8.7 journeys, §12.1 what carries forward, the v2 paragraphs
  in §6.2, §6.5, §6.6, §7.2, §7.3). These are the starting picture for the v2
  spec and nothing more. The v2 spec is expected to contradict them where
  evidence says so (§14).

When the v2 spec is published, the sketches in this document are replaced by
one-line pointers to it, the P2 rows stay as the record of what v1 promised,
and this document's status changes to "v1, superseded for v2 planning."

## 13. Glossary

| Term | Meaning |
|---|---|
| **Canon** | The Bhagavad Gita text and translations from the `gita/gita` dataset |
| **Pack** | A named set of one teacher's sources (public YouTube playlists in v1.0; other types later) plus the transcripts and translations generated from them and the reviewed artifacts that ship with it |
| **Manifest** | The file in the repo that describes a pack by playlist and video IDs, without content |
| **Lesson** | One email: verse, meaning, teacher passage, question, footer |
| **Idea** | The unit of a lesson: one verse or a short run of verses forming one thought |
| **Learner** | A person receiving lessons |
| **Reviewer** | A person on the operator's review list who receives the review edition by email and replies with corrections. v1.1 only; retired at v2 in favor of automated evals |
| **Review edition** | The learner's lesson plus an appendix of the raw source material behind it |
| **Long form** | The static page for a lesson with the full verse record, context, and the teacher's complete passage |
| **Operator** | The person running a deployment and managing learners and reviewers |
| **Operator identity** | The address every message is sent from: the operator's own. Udaya's Google account address in v1 |
| **Ops digest** | The weekly operator email summarizing sends, failures, reactions, ingestion, and cost |
| **Story track** | The opt-in second daily lesson that walks the Bhagavatam series in order (v1.1) |
| **Canon-only fallback** | A lesson sent without a teacher passage because nothing in the pack was relevant enough; always flagged to the operator |
| **Audit log** | The machine-readable record of every fidelity check: claim, source checked, decision, decider, keyed by lesson ID |
| **Golden set** | Lessons marked confirmed-good or corrected in the audit log, used as automated fidelity evals from v1.1 onward |
| **Gate** | An exit criterion between versions: gate 1 from v1.0 to v1.1, gate 2 from v1.1 to v2 (§10) |

## 14. How this spec changes

This document is not set in stone. It is expected to change as testing,
reviewer feedback, reactions, and the first weeks of real delivery teach us
what learners actually do. What is fixed is how it changes:

- **By pull request, like code.** Every change to this spec is a commit with
  a reason, reviewed before merge, and the header's version and date move
  with it. Nothing changes silently.
- **Load-bearing sections change only by explicit decision.** The fidelity
  contract (§6.2), the non-goals (§5), and the decision that v1 is private
  (§3) have tests, review rules, and commitments to reviewers derived from
  them. A change to any of these is a decision the owner makes on purpose,
  recorded in the commit, not a drift.
- **Everything else evolves with evidence.** Lesson structure, tone, defaults,
  cadence, journeys, requirements priorities, and metrics targets are all
  expected to move as the service is used. A change should cite what was
  observed.
- **The v2 journeys (§8.7, §12.1) are sketches by design.** They exist so v2
  planning starts from a shared picture. The v2 spec is written after v1 has
  run, and it will contradict parts of the sketch. That is the point of
  running v1 first.
