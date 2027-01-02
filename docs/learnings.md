# Learnings: building Gita Agent with agentic development

A running log of what building this project with an AI coding agent
actually taught us, kept as raw material for a blog article on Udaya's
website. Entries are dated and terse. The article outline at the end grows
as themes recur. Nothing here is polished; that is the point.

Conventions: **Observation** is what happened. **Lesson** is what we would
tell someone else. **Evidence** points at the commit, doc, or moment.

---

## 2026-09-12 · Day one of the redesign

### Spec-driven development, in practice

- **Observation.** The product spec started as a 13-section draft written in
  one pass. Section-by-section review by the owner produced roughly forty
  commits of changes in one evening, including two new sections, a
  nineteen-rule fidelity contract, and a requirements table that doubled
  from 12 to 27 P0s once it was reconciled against the sections above it.
- **Lesson.** The first draft of a spec is a conversation starter, not a
  spec. The value came from the owner reading every section and asking
  "what about X?" and the agent immediately folding the answer back into
  the document with a commit. The document was never out of date for more
  than a few minutes.
- **Lesson.** Reconcile the requirements table *last*, against the finished
  narrative sections, and do it as a wholesale rewrite rather than patches.
  Half the P0s were implied by sections 6 through 8 and had no row.
- **Lesson.** Mark which sections are load-bearing (the fidelity contract,
  the non-goals, "v1 is private") and require an explicit decision to
  change them. Everything else evolves with evidence. Write that policy
  into the spec itself (§14).
- **Evidence.** `docs/product_spec.md` history on `chore/clean-slate`.

### Probe before you spec

- **Observation.** A thirty-minute feasibility probe on one real video,
  before any spec was written, removed most of the previous architecture.
  Gemini on Vertex transcribed and translated Telugu audio directly from a
  YouTube URL with start and end offsets, in one call, at roughly a tenth
  of the cost of the two-step Chirp-then-Gemini pipeline. No download, no
  ffmpeg, no audio bucket.
- **Lesson.** When a design hinges on whether a model can do a thing, spend
  the first hour finding out on real input. The answer changes the spec
  more than any amount of reasoning about it.
- **Evidence.** Memory notes for 2026-09-12; probe artifacts in the session
  scratchpad; product spec §7.2 "Source types".

### Mocked tests can be a perfect green lie

- **Observation.** The v0 codebase had 167 passing tests. The real Chirp 3
  endpoint rejected the code on the first real call: the model exists only
  in the `us` multi-region, and the module pointed at `global`. Every test
  mocked the client, so nothing could have caught it. The planned
  real-recording integration test (Phase 4.8) had never been run.
- **Lesson.** A test suite that never touches the real service proves the
  code is consistent with its own assumptions, nothing more. Put one real
  end-to-end run in phase 1, not phase 8, and treat "all tests pass" as
  necessary, not sufficient.
- **Evidence.** `git show v0-legacy:ingestion/transcription.py`, the
  `recognizers/_` path under `locations/global`.

### "Open data" needs provenance checking too

- **Observation.** The open Gita dataset's English translations had all
  been rewritten by GPT-3 in 2023 with a "fix grammar" prompt, with the
  translators' names still attached. The originals survived in an archive
  folder. This was found because the fidelity rules ("never attribute
  generated text to a named source") were written before any code, and
  checking the data against them was the obvious next step.
- **Lesson.** Write the fidelity rules first, then audit every input
  against them, including the inputs that come with a permissive license.
  A license on a compilation says nothing about what was done to its
  contents or who owns them.
- **Lesson.** Pin data sources by commit hash and treat upgrades as
  reviewed changes with a diff. The dataset had not changed in three years,
  and pinning still mattered, because the *choice of file within it* was
  the whole question.
- **Evidence.** Product spec §7.1; content spec §2.4 and §2.5.

### Evals must track the model, and humans become the evals

- **Observation.** The owner raised, unprompted, that evals written against
  one model's capability go stale as models improve. Separately, the
  reviewer role (her father, then others) was designed to retire at v2, with
  the reviewers' verified judgments becoming the golden set that runs as
  automated evals.
- **Lesson.** Separate deterministic unit tests (pipeline code) from
  model-dependent evals (fidelity, translation quality). Pin model ID and
  prompt version on every eval run and every produced artifact. Re-baseline
  the evals on each model change and grow the golden set rather than
  declaring it done.
- **Lesson.** Design human review so that its output is machine-readable
  from day one (claim, source checked, decision, decider, keyed by artifact
  ID). Then the humans are building the test suite whether they know it or
  not.
- **Evidence.** Product spec §6.2 model independence, §6.6, §10.2; content
  spec §8.

### Small process choices that paid off immediately

- **Tag and delete, don't archive.** Old code went to a git tag
  (`v0-legacy`) and was removed from the tree; only the docs got an
  `archive/` folder. Dead code in the tree confuses reviewers, test
  discovery, and every new reader. Reuse is by deliberate copy from the tag.
- **Trunk-based with short branches, PRs deferred.** Forty commits pushed
  to a branch for backup without opening a PR, because the AI code reviewer
  (Greptile) only reacts to PRs and its rules were not yet rewritten for the
  new design. Reviewer config is derived from the technical spec, so it
  waits for the technical spec.
- **Confirm shared-state actions, do local ones freely.** The agent asked
  before every push, API enablement, budget creation, and reminder, and did
  not ask before edits, commits, or tests. The owner never had to wonder
  whether something had left the laptop.
- **Persistent memory files.** Decisions, their reasons, and "where we
  stopped" live in plain markdown outside the repo, indexed by a one-line
  table of contents. The next session resumes without re-explanation. The
  repo holds what is derivable from the repo; memory holds only what is not.
- **Budget alert plus in-pipeline cost accounting.** Not either. The alert
  is the backstop; the weekly digest with per-call token sums is the real
  cost view.

### On multi-agent orchestration and sub-agents (so far: not needed)

- **Observation.** The entire spec phase ran as one agent in one long
  conversation with the owner. No sub-agents were spawned. The work was
  sequential by nature: each answer changed the next question.
- **Lesson (provisional).** Orchestration earns its place when work is
  parallel and independent: reviewing four spec documents against each
  other, running the review loop on several PRs, generating and validating
  chapter groupings for eighteen chapters at once. Spec writing with a
  human in the loop is not that. Reach for one agent with good memory
  first.
- **To revisit** when the technical spec review, the Greptile triage loop,
  and phase 1 implementation start. Expected candidates: a review loop
  agent that polls PRs and triages findings for a human decision; parallel
  sub-agents for per-chapter content generation and validation; a
  fidelity-eval runner.

### Human-agent collaboration, small things

- Rendering matters: the owner preferred the rendered markdown card over
  the raw file pane and said so. Ask which view someone wants before
  switching it.
- Late in the evening the owner said she could not review as closely and
  asked the agent to review its own requirements table "with a fine-tooth
  comb" and report gaps. That produced eighteen findings in three groups
  (fix without asking, add, needs a decision). Being explicit about which
  findings need the human is what made the list usable at 11pm.
- A question phrased as "is that right?" about what a push would do to
  `main` was worth a careful, literal answer before acting. The mental
  model gap (push equals merge) would have caused a real scare.


## 2026-09-13 · Day two: the content spec and the first sub-agent

### An independent reviewer catches what the author cannot

- **Observation.** After the owner and the agent had reviewed the product
  and content specs together over two days, the agent ran a single
  sub-agent with one instruction: read both documents completely and report
  only concrete inconsistencies. It returned eighteen findings in seven
  minutes. Several were things the authoring agent had introduced itself
  and could not see: a "soft" banned-word tier in one document that
  contradicted three absolute statements in the other; a message type
  tagged v1.0 in one table and v1.1 in every other place; a role whose
  daily position was undefined once learners could be at different points;
  cross-references to requirement IDs that had been renumbered.
- **Lesson.** The author of a document is the worst reviewer of its
  consistency, and that is as true of an agent as of a person. A reviewer
  with no memory of why anything was written, reading only what is on the
  page, is the cheapest strong check available. It is worth running before
  every "are we good to go" moment.
- **Lesson.** Scope the reviewer narrowly. "Report only concrete
  inconsistencies, quote both sides, suggest a one-line fix, do not edit"
  produced a list that could be applied in one pass. A general "review
  this" would have produced opinions.
- **Lesson.** The files changed under the reviewer while it read (the
  authoring agent kept fixing its own findings in parallel). The reviewer
  noticed the modification times, re-verified every finding against the
  current text, and dropped the ones already fixed. That is the behavior to
  ask for explicitly when review and editing overlap.
- **Evidence.** Commit 0810ad9, "Apply independent cross-spec review: 18
  findings."

### The technical spec review: 81 findings, and which ones would have hurt

- **Observation.** The same narrowly scoped reviewer pattern, applied to
  the first draft of the technical spec against both upstream specs,
  returned 81 findings. Roughly a third were cross-reference and naming
  slips. A third were mechanisms the content spec defined that the data
  model had not carried (the trace record had no shape; overrides had no
  record; fixed texts had no file). The last third were the ones that
  matter: Cloud Scheduler cannot trigger a Cloud Run *Job* with an OIDC
  token, only a Service; a Gmail refresh token minted while the OAuth
  consent screen is in "Testing" dies after seven days, which would have
  silently killed delivery on day eight; a single-task ingest with a
  one-hour timeout cannot process 85 hours of video; mail security
  scanners prefetch links, so unsubscribe on GET would have unsubscribed
  people; a base64 payload is not opaque, so the learner ID was in every
  URL; a lost Gmail response retried "byte-identically" is a duplicate
  email, because Gmail has no idempotency key.
- **Lesson.** An author's first architecture draft is optimistic about
  platform details it has not exercised. The reviewer caught platform
  behavior the author "knew" but had not checked. Each of these is cheap
  to fix in a document and expensive to discover in production.
- **Lesson.** Ask the reviewer to grade its own confidence. The prompt
  asked it to say when it was not sure; it did, on three items (embedding
  batch size, YouTube-hours quota on Vertex, timestamp origin for clipped
  windows), and those became contract tests rather than assertions.
- **Lesson.** Some findings are decisions, not fixes. Five became open
  questions for the owner (region, custom domain, OAuth flow, judge model,
  reactions-on-GET). Separating "fix" from "decide" is part of applying a
  review.
- **Lesson.** Rewrite, do not patch, when findings exceed a few dozen.
  Applying 81 edits to an 800-line document would have left seams; the
  rewrite took the findings as a checklist and produced a coherent
  document, then the content spec was aligned in one pass.
- **Evidence.** Commit a946d5f; technical spec §8.2, §8.4, §9, §13, D17–D20.

### How many review passes, and when to stop

- **Observation.** The technical spec went through two independent
  sub-agent reviews in sequence, each a fresh reader with no memory of the
  other or of the author's reasoning. Pass one returned 81 findings and
  led to a full rewrite. Pass two, on the rewrite, returned 35, and
  several of those were errors introduced by the rewrite itself: an
  "is the learner still active" check placed after the send instead of
  before it, a retry rule that contradicted the new forward-only state
  machine, a resend that shared the daily delivery key and would have
  blocked the day's lesson. The fix was a draft too.
- **Lesson.** The number of passes is not the rule; convergence is. Three
  signals say another pass is worth its cost: the finding count is still
  dropping steeply (81 to 35 is healthy; 81 to 70 means the process is
  broken); the last pass still found something that would break in
  production; and the findings are still about the original content
  rather than seams from the previous fix. Stop when a fresh reader finds
  nothing you would act on, or only cosmetics.
- **Lesson.** For a large artifact that is rewritten between passes, the
  third pass is usually where convergence happens, which is why "three"
  feels like a magic number. It is not a number; it is where the curve
  flattens for that size of change. A one-paragraph edit needs one pass.
- **Lesson.** Neither the human owner's read nor the author agent's first
  draft is sufficient, and neither is one independent pass. The owner
  finds what is wrong for the product; the independent reader finds what
  is wrong in the document; the second independent reader finds what the
  fix broke. Each catches a different class.
- **Cost.** Each pass on three documents totalling about 3,000 lines took
  eight to ten minutes and roughly 170k tokens. Against the cost of
  discovering "Scheduler cannot trigger a Job with OIDC" on deploy day,
  that is cheap, and the curve makes the stopping point visible.
- **Evidence.** Commits a946d5f (after pass one) and 4b6ec30 (after pass
  two); finding counts 81 → 35.

### When the human's question is better than the spec

- **Observation.** Three of the day's most consequential changes came from
  the owner asking a plain question the spec had glossed over: "what is the
  scoring algorithm?" (there was none; the confidence grade was the model's
  self-report), "what happens to the low entries, do we log them?" (nothing
  was recorded; the composition trace did not exist), and "is the banned
  list a bit restrictive?" (it was; a single tier that blocked sends).
- **Lesson.** A spec reads as complete until someone asks how a specific
  thing actually happens. Walking a reader through the document section by
  section, and answering every "how" with a mechanism rather than a
  reassurance, is the review. Each of those three answers became a section
  with a table and a test.

### Serverless as the lesson, not the label (running thread)

- **Observation.** The owner asked whether there was "a place for
  serverless" in the design. The design was already entirely serverless:
  Cloud Run Jobs and a Service that scale to zero, Firestore, Cloud
  Storage, Secret Manager, Pinecone serverless, a managed cron. The label
  had never been applied because each choice had been made on its own
  merits (zero idle cost, no instance, transactional create).
- **Lesson.** Serverless is less a platform than a set of habits the
  platform forces: stateless execution, idempotency answered from the
  store, cold starts accepted and measured, least privilege per component,
  observability without hosts, and event-driven flow where it earns its
  place. Each of these already had a mechanism in the spec before anyone
  called the architecture serverless. Learning the habits is the point;
  the label follows.
- **Thread to continue in implementation.** Record, as each lands: the
  first time a killed job recovers cleanly from the delivery record; the
  measured cold start of `links` and of `deliver`; the first double-send
  prevented by the transactional create; the first least-privilege
  denial caught in a contract test; and, in v2, the move from polling to
  Pub/Sub push for inbound replies.
- **Evidence.** Technical spec §1.1, D3, D8, D12.

### Small things

- The lesson count and the episode count were both written as targets and
  both had to be rewritten as outcomes of the grouping rules. A number in a
  spec is read as a limit unless the spec says it is not.
- "Tradition" was a hedge for "Hinduism." The owner asked for precision;
  the primer got better and the reference section (content spec §7.0) came
  out of the same question, with the teacher's own words cited to a
  timestamp.
- Pruning guidance from prompts as models improve, while keeping
  constraints, is now written policy (content spec §5.3). The owner raised
  it from the observation that natural-language instructions, in prompts
  and in skills alike, can hold a more capable model below what it could
  do.

## 2026-09-16 · Day three: convergence, simplification, and the first reviewed PR

### Review loops converge on completeness, not on simplicity

- **Observation.** Seven independent review passes on the technical spec
  found 81, 35, 27, 13, 11, 4, and 3 issues. Each finding was real and each
  fix was correct. The delivery mechanism went from one paragraph to a
  state machine with seven statuses, six document kinds, per-kind
  preconditions, a 180-second timeout sweep, welcome attempt numbers, an
  "uncertain" state for lost responses, key-rotation grace periods, and a
  dozen operator recovery commands. The owner read it and said: I think
  this might be over-complicated. She was right.
- **Lesson.** A reviewer's job is to find what is wrong; it has no
  incentive to find what is unnecessary. Every pass asked "what breaks?"
  and never "what could we not build?" Seven passes of that produce a
  design that is correct for a thousand learners and heavy for one. The
  question "is this proportionate to v1?" has to be asked by a person
  holding a complexity budget, and it has to be asked between passes, not
  after.
- **Lesson.** Distinguish the guarantee from the mechanism. The product
  spec's guarantees (never send twice, never skip silently, fidelity over
  completeness) are load-bearing. The mechanism that enforces them can be
  as small as one create-if-absent document and a failure notification
  when the only learner is also the operator who reads the notification.
  The elaborated machine is the right answer for v2 and belongs in a
  hardening backlog, not in v1.0.
- **Lesson.** Stop signals for a review loop, revised: the count is
  converging *and* the findings are no longer changing behavior *and* a
  human has judged the result proportionate. The third condition is the
  one the loop cannot supply.
- **Practical note.** Sub-agents reading three thousand lines stalled
  twice; giving them exact line ranges and a word cap made the later
  passes take under two minutes. Narrow the reader as the target narrows.
- **Evidence.** Commits 4755707 through 95d912d; the seven pass results in
  the session transcript; the owner's message that stopped the loop.

### Sub-agents stall on whole-file reads; give them line ranges

- **Observation.** The fifth review pass failed twice with "no progress for
  600 seconds" while reading three files totalling about 3,300 lines. The
  retry was told exact line ranges to read with offset and limit, and to
  keep its answer under a word cap. It finished in two and a half minutes.
  The sixth and seventh passes, scoped the same way, took under two minutes
  each.
- **Lesson.** As the review target narrows, narrow the reader. A sub-agent
  asked to "read all three documents" spends its budget on context it will
  not use and can stall before it writes a word. State the line ranges,
  the scenarios to trace, and the output cap.

### The simplification pass: keep the guarantee, shrink the mechanism

- **Observation.** After the owner stopped the review loop, the delivery
  section was cut from seven statuses to four, six document kinds to four,
  and a dozen recovery commands to three, in one pass with the owner
  choosing the line. Nothing was discarded: every removed mechanism went
  into an appendix with the scenario it addresses and the point at which it
  becomes worth building.
- **Lesson.** "Keep the guarantee, shrink the mechanism" is the move. The
  product guarantees (never send twice, never skip silently) did not
  change; the machinery that enforces them was sized to one learner who is
  also the operator. The appendix is what makes the cut safe: the work of
  seven reviews is scheduled against evidence rather than lost.
- **Evidence.** Technical spec §8 and Appendix B; commit 2a274db.

### The first PR under our own review rules

- **Observation.** The clean-slate PR, docs only, was reviewed by Greptile
  under the twelve rules derived from the technical spec. Score 0 of 5,
  four findings, every one real: a retry path that could double-send when
  two runs overlapped, a missed-window scan that only looked back two
  days, a product-spec claim that a forwarded link "opens for no one
  else" which a bearer token cannot deliver, and a timestamp contract
  stated two different ways in two specs. Each finding cited the rule it
  fired under and the spec section it contradicted. Fixed in one commit;
  re-review 5 of 5.
- **Lesson.** Rules written as "this document must be consistent with that
  section" work, on documents as well as code. The reviewer had the specs
  as context and used them. The one overclaim it caught in the product
  spec had survived seven independent passes that were reading for
  mechanism, not for promises.
- **Lesson.** Greptile does not post a new comment on re-review. It edits
  its original summary in place, increments "Reviews (N)", changes the
  last-reviewed commit, and reacts with a thumbs-up on the request. A
  triage loop that waits for a new comment waits forever. Detect the
  edit.
- **Evidence.** PR #1; commits 16307c3 and aa1487f.

### Phase 0 complete

- The specs and the review rules are on `main`; the v0 code is a tag.
  Sixteen calendar days from "let's redesign" to a merged clean slate,
  across four working sessions with the owner. The next PR is the first
  with code in it, and it will be reviewed the same way.

---

## 2026-12-27 · Day four: coming back after three months

### A finished spec is not progress you can run

- **Observation.** The project sat untouched from 2026-09-16 to
  2026-12-27. On return, `main` held about 3,600 lines of specification
  and no code. The plan on file needed roughly twenty sessions and two
  thirty-day gates. The owner had seven days.
- **Lesson.** Spec-driven development has its own failure mode: the spec
  becomes the product. Seven review passes hardened a delivery state
  machine for software that did not exist. A spec should be only as long
  as the next thing to be built needs, and something should run end to
  end before the second review pass.
- **Evidence.** `git ls-files` on `main` at 3e171d9; `docs/task_plan.md`.

### Take inventory before you plan

- **Observation.** A read-only inventory of the cloud project took a few
  minutes and changed the conversation. Of twelve designed pieces, one
  was proven (Gemini transcribing from a YouTube URL). The database and
  scheduler APIs were not even enabled, the vector index was empty, and
  both stored secrets were stale. The owner's sense that the
  infrastructure was "heavy" was right, and none of the weight had been
  built yet.
- **Lesson.** After any gap, list what actually exists before reading
  what was planned. The documents describe intent; the consoles describe
  reality. The gap between them is the real starting point.
- **Evidence.** `docs/mvp_spec.md` §8.

### The design was sized for users who do not exist

- **Observation.** Most of the September machinery (signed link tokens,
  a web service for reactions, a database, learner isolation, a digest)
  protects other learners' data. There is one learner, and she is the
  operator. Removing the imagined users removed the vector index, the
  database, the web service and two of three jobs, without touching what
  a lesson is.
- **Lesson.** Separate the guarantee from the mechanism, then ask who the
  mechanism is for. Keep the guarantee (here, the fidelity contract) and
  build only the mechanism today's users need. The fuller design is not
  wasted; it is the map for later.
- **Lesson.** At small scale, files beat services. A few thousand
  transcript segments are a dictionary lookup and one matrix
  multiplication, not a vector database.
- **Evidence.** `docs/mvp_spec.md` §4.

### Storing someone else's content: private copy, not redistribution

- **Observation.** Committing transcripts to git looked convenient
  (history, diffs, backup). The repository is public, and the transcripts
  are the teacher's discourses in full. The answer was a private bucket
  with versioning, a git-ignored local copy, and only playlist IDs in
  the repo.
- **Lesson.** Decide where third-party content lives before generating
  it, because git history is permanent. And do not re-derive it on every
  run: a model will not produce the same transcript twice, and citations
  need a source that holds still.

### A paid dependency in the loop can stop silently

- **Observation.** The review bot had been paused since 2026-10-31 at
  zero credits with no card on file. Nothing failed loudly; there were
  simply no reviews.
- **Lesson.** Any external service in an automated loop needs a visible
  "is it alive" check, and the loop needs a fallback reviewer so it does
  not depend on one subscription.

### What a software factory is, for a project this size

- **Observation.** The owner asked what a "software factory" means in
  practice. Working answer: the human owns the spec and the acceptance
  checks; agents build, review and fix in a loop until the checks pass;
  the human merges and judges the output for taste. Five parts: spec,
  acceptance scenarios the builders cannot weaken, a queue of small
  tasks, builder agents (one task, one PR), and gates on every PR.
- **Lesson.** Multiple agents help only after the work is split along
  clean boundaries. Agree the spec and the shared data shapes
  single-threaded first; then build modules in parallel. Swarm earlier
  and four agents hold four ideas of what a segment is.
- **Lesson.** In September we built the spec and the review gate and
  skipped the part in the middle that produces software. A factory with
  no production line is a quality department.
- **Evidence.** `docs/mvp_spec.md` §9.

---

## 2026-12-27 · Day one of the factory: two PRs, four findings, one blocked merge

### The reviewer earned its keep on its first day back

- **Observation.** Greptile, running under rules rewritten that morning,
  reviewed the spec PR and the skeleton PR. Four findings, all real: a
  delivery sequence that could repeat a lesson after a failed state
  write; a triage command that could accept a stale review; a
  transcript-in-git check that non-ASCII filenames slipped past because
  git quotes them; and a segment shape missing the confidence grade the
  retained content spec depends on.
- **Lesson.** The two code findings came from the reviewer reading the
  spec and the code together. The filename one is the sort of thing the
  author of a test does not see, because the author is thinking about
  the rule and the reviewer is thinking about how it fails. Give the
  reviewer the spec as context and it reviews against intent.
- **Lesson.** Rewrite the review rules before the first code PR, not
  after. Rules describing last quarter's architecture would have flagged
  the absence of a database.
- **Evidence.** PR #2 and PR #3.

### Guardrails that actually stop the agent

- **Observation.** The owner agreed that the agent merges routine PRs
  and she decides spec changes. Minutes later the agent fixed a review
  finding in the spec and tried to merge that PR itself. The permission
  layer refused. It also refused a force-push after a rebase; a plain
  merge did the job.
- **Lesson.** A policy written in a document is a statement of intent.
  The same policy enforced by something outside the agent (a permission
  check, branch protection, a required status check) is a guarantee.
  Autonomy is safe to grant in proportion to how much of the policy is
  enforced rather than remembered.
- **Lesson.** Decide what is protected by naming things, not by
  describing risk: the spec file, the fidelity tests folder, anything
  that spends money or sends mail. Names can be checked.

### Shapes first paid off within the hour

- **Observation.** Fixing the shared record shapes before any module
  meant the reviewer's "segments lack a confidence grade" finding cost
  one field and three tests. Found after four modules were built against
  the shape, it would have touched all of them.

### The canon, loaded for real

- **Observation.** The loader was written against an invented source of
  the right shape, then run on the real pinned dataset: 701 verses, the
  same bytes on a second build. The real data showed quirks the spec had
  predicted (numbers stored as text in the first record) and ones it had
  not: "Dhritarashtra said  What did my people" with a doubled space
  where a colon was lost, a lower-case "krishna", "my body ivers".
- **Lesson.** Verbatim means verbatim. The loader keeps the slips; the
  place to correct them is a reviewed override with a note, never a
  quiet fix in code. A source checksum pins the content so it cannot
  change underneath a lesson.
- **Evidence.** `gita/canon/`, `tests/fidelity/test_canon_is_verbatim.py`.

---

## 2026-12-28 · The first real transcription run

### A probe that passes is one sample

- **Observation.** A one-window probe of the September model came back
  clean: seven passages, confidence "high". The full six-window run on
  the same model then produced, in one go: a window that stopped after
  two minutes of an eleven-minute clip, a window with suspiciously even
  ninety-second timestamps that ended two minutes short, a window whose
  JSON would not parse, and end times past the end of the clip. Every
  one of them reported confidence "high".
- **Lesson.** A model's report of its own confidence says nothing about
  whether it finished. Completeness has to be checked from outside: does
  the output account for the whole clip, with no holes. That check, not
  the model's grade, is what stops a silent gap in the teacher's words.
- **Lesson.** Save only output that passed the checks. The pipeline
  treats a saved window as done forever; saving first and validating
  later would have made the bad windows permanent.
- **Lesson.** Each real failure became a named test case ("three
  passages covering two minutes", "an 11:00 end on a 10:30 clip"). The
  unit tests written before the run were all green and none of them
  described what actually went wrong.
- **Evidence.** `tests/unit/test_ingest.py`, `gita/ingest/parse.py`.

### Re-verify the model, do not inherit it

- **Observation.** The spec named the model proven in September. Three
  months on, a newer one in the same family handled the window the old
  one abandoned: full coverage, twelve passages with uneven, plausible
  timestamps, and a sixth of the hidden reasoning tokens. Same clip,
  same prompt, same settings.
- **Lesson.** A model ID in a spec is a snapshot. Listing what is
  available and running the hard case on two candidates took five
  minutes and decided more about quality than any prompt change would
  have. This is the "evals must track the model" lesson from day one,
  met in practice.
- **Evidence.** `packs/chaganti-gita-telugu/manifest.json`.

---

## 2026-12-28 · The owner's ear found what every check missed

### Plausible output, invented timestamps, missing speech

- **Observation.** The owner, who understands Telugu, played one passage
  and said the English did not match what the teacher was saying. The
  English did match the stored Telugu. The timestamp was the lie: that
  passage is spoken about two minutes earlier. Re-transcribing the same
  stretch in one-minute clips showed the drift growing to three minutes
  across a ten-minute window, and showed that about a third of the
  window's speech was missing. The model had transcribed the first part
  faithfully, thinned out the rest, and spread evenly spaced timestamps
  over the whole clip so that it looked complete. It reported high
  confidence. The coverage check passed, because it trusted the
  timestamps.
- **Lesson.** A check built on the model's own output inherits the
  model's errors. Coverage measured from model-supplied timestamps
  measured nothing. The checks that work come from outside: the window's
  boundaries taken from the plan, and the amount of speech per second
  compared with what real speech looks like.
- **Lesson.** Do not ask a model for a fact you can supply yourself.
  The timestamps were never needed from the model: with one passage per
  two-minute window, the start time is simply where the clip starts.
  The redesign removed the failure by removing the question.
- **Lesson.** Shorter units, more calls. The same model that dropped a
  third of a ten-minute clip captured two-minute clips faithfully: 21%
  more text over the hour, every minute found in the right window.
  The cost rose by about a third per hour of video.
- **Lesson.** The reviewer bot found six real defects in this module and
  none of them was this one. Automated review reads code against a
  spec; only someone who knows the language and listens to the source
  can say the output is wrong. The human milestone is not ceremony. It
  caught the one defect that would have made every lesson's citation
  untrustworthy, a day before sixteen more videos were paid for.
- **Lesson.** The owner's instinct was to note it and move on. The
  agent's job was to say plainly that it was bigger than it looked and
  cheap to fix now. Raising the stakes honestly is part of the role.
- **Evidence.** `gita/ingest/windows.py`, `gita/ingest/parse.py`,
  `packs/chaganti-gita-telugu/prompts/transcribe_v2.txt`.

---

## 2026-12-28 · Milestone 2 passed, and a word with two meanings

- **Observation.** On the two-minute run the owner checked four or five
  passages and found the Telugu and English matching cleanly. Her one
  note: the teacher says *manasu*, which the model rendered as "mind";
  in Telugu it is just as much "heart". Both are right. She chose to
  leave it and have her father review such choices later.
- **Lesson.** Faithful translation still involves choices the source
  does not settle. The useful response is not to pick a rule now but to
  record the word, keep the Telugu beside every English passage so the
  choice stays visible, and bring in the person with the ear for it when
  there is enough material to judge.
- **Lesson.** Fixing the mechanism (window size) changed what the human
  review could see. On the first run she was checking whether the link
  pointed at the right minute; on the second she was noticing a nuance
  of one word. Review quality depends on what is left to find.

---

## 2026-12-28 · Matching verses to passages: the data answers back

### Count before you design the lesson

- **Observation.** With all seventeen videos transcribed (534 two-minute
  passages), a count took one minute: the teacher directly cites 46 of
  the 701 verses. All twenty of chapter 12, eleven of chapter 2, and
  almost nothing in nine whole chapters. The three series are talks on
  themes, not a verse-by-verse commentary. The lesson design written in
  September assumed a passage for most verses.
- **Lesson.** A design that depends on the shape of the content should
  be checked against the content as soon as it exists. The spec said
  "find what the teacher says about this verse"; the corpus says that
  for most verses he says nothing specific. That is a product question
  for the owner, not a retrieval bug to engineer around.

### Raw similarity said everything matches

- **Observation.** Every verse and every passage is about the Gita, so
  raw cosine similarity between any verse and any passage sat between
  0.66 and 0.75. The passages he actually cites scored 0.74; random
  pairs scored 0.66. A threshold on that is nearly useless. Subtracting
  the average vector from each set first spread the scores out: cited
  pairs at a median of 0.22 against 0.00 for all pairs, and the cited
  passage in the top five for 41 of 46 verses, up from 36.
- **Lesson.** The citations the transcription step had tagged became a
  free evaluation set for the retrieval step. Forty-six verses with
  known right answers were enough to choose between two methods in a
  minute, with no hand labelling.
- **Lesson.** Look at the failures by eye before trusting the number.
  Six random uncited verses with their best match: one genuinely on
  point, five matched on a shared word (cow, sleep, body). The score
  separated them, which is what made a threshold credible at all.
- **Evidence.** `gita/retrieval/`, `EmbeddingSet.centred`.

---

## 2026-12-28 · The first real lesson

- **Observation.** With canon, passages and matching in place, a
  complete lesson for verse 12.13 composed on the first run: the verse
  from the canon, the teacher's passage condensed to about 150 words
  with his brinjal-and-ginger example intact, a three-sentence
  explanation and a question. Two model calls, a few cents.
- **Lesson.** The teacher's section is condensed by a call that sees
  only his passage, never the verse. The model cannot blend what it
  knows about the verse into his voice because it is not told which
  verse it is. Structure enforces the rule that a prompt could only
  request.
- **Lesson.** Tell a model "no quotation marks of any kind" and it will
  also drop apostrophes, writing "ones own duty". Constraints need to
  say what is still allowed.
- **Lesson.** The banned-word check first flagged "secretary" for
  "secret". A mechanical check needs its own tests for what it must not
  catch.
- **Evidence.** `gita/compose/`, `tests/fidelity/test_lesson_fidelity.py`.

---

## 2026-12-28 · The product changed shape when the data arrived

- **Observation.** Three months of specification described a lesson
  built around a verse, with the teacher's passage attached when one
  matched. With the corpus counted (46 of 701 verses named) and seven
  sample lessons of each kind composed, the owner chose the opposite
  arrangement from her car: follow his talks, and attach the verses he
  refers to. The decision took one message.
- **Lesson.** Cheap prototypes beat argued options. A table of three
  choices got a decision only once there were real lessons behind each
  row. The prototype was a scratch script reusing merged pieces; it
  cost an hour and no spec change.
- **Lesson.** The inversion was small in code because the parts were
  already separate: canon, passages, matching, condensation,
  validation, rendering. A design that kept "the verse" and "his
  passage" as independent sources could be re-centred on either. Had
  the lesson been one prompt that wrote everything, this would have
  been a rewrite.
- **Lesson.** Asking the model to group clips into complete thoughts
  worked on the first try: thirty two-minute clips became ten lessons
  with sensible boundaries. The mechanical two-minute cut that fixed
  transcription is the wrong unit for reading; the fix was a second,
  cheap pass that regroups, not a return to long windows.
- **Evidence.** `docs/mvp_spec.md` §6.7.
## 2026-12-28 · A request that thinks for twenty minutes

- **Observation.** Grouping one talk's clips into lessons worked in a
  probe in under a minute. Run across all seventeen talks, the third
  request hung for twenty minutes and ended with the connection reset.
  A sixteen-clip slice of the same talk hung for nine. The same slice
  with the model's hidden reasoning capped at 2,048 tokens answered in
  three seconds. Even capped, an occasional request still stalled until
  a two-minute timeout abandoned it and the retry went through.
- **Lesson.** Unbounded reasoning is an unbounded cost and an unbounded
  wait. Every model call in a pipeline needs three ceilings set on
  purpose: output length, reasoning budget, and wall-clock time. The
  defaults for all three assume someone is watching.
- **Lesson.** Size the timeout to the work. Ten minutes was right for
  transcribing two minutes of video and wrong for a text request that
  should take seconds; a stuck call was being waited on for as long as
  a slow one would have been.
- **Lesson.** Because each talk's accepted grouping is saved as soon as
  it passes its checks, every failed run still made progress, and the
  fix could be tested by simply running again.
- **Evidence.** `gita/compose/generate.py`, `gita/sequence/group.py`.

---

## 2026-12-28 · The daily job, and the fake that hid a bug

- **Observation.** The job that sends a lesson was written with its
  storage behind a small interface: a folder for tests, a bucket in
  production. All the unit tests passed against the folder. The first
  test that used the folder the way the bucket is used (list everything
  under the key `canon/canon.json`) returned nothing, because the folder
  version treated a prefix as a directory and the bucket treats it as
  text.
- **Lesson.** A fake is a second implementation, and it can disagree
  with the real thing in exactly the places the tests do not look. Test
  the fake against the real service's rules, not only the code against
  the fake.
- **Lesson.** The order of the last three steps is the whole design:
  send, then record, then advance. A failure before the send changes
  nothing and tells the operator. A failure after it must never cause a
  second send, so the record is written create-if-absent and every run
  starts by repairing the position from the records.
- **Lesson.** A dry run that goes all the way to "would send this" from
  the production bucket, and writes nothing, is the cheapest rehearsal
  there is. It took sixteen seconds and proved the fetch, the
  composition and the rendering before any password existed.
- **Evidence.** `gita/deliver/`, `deploy/README.md`.

---

## 2026-12-28 · The owner rewrote one question, and that became the prompt

- **Observation.** The owner read a sample lesson and liked it, except
  for the closing question: "What difference does it make to view a
  difficult struggle as a place where righteousness must be upheld?"
  Every mechanical check had passed it. In explaining the lesson back
  to her, the agent had paraphrased the same question in plainer words,
  and she pointed at the paraphrase: that is how it should read.
- **Lesson.** Validation can say a question is one sentence, short
  enough and free of banned words. It cannot say whether a person can
  hold it in her head on the way to work. Only the reader can, and one
  specific reaction to one real example is worth more than a page of
  style rules written in advance.
- **Lesson.** Her preferred wording went into the prompt as a
  before-and-after pair, with the reason (the question is the part she
  carries with her) and a note not to copy the example's shape. Across
  seven real lessons the questions came back shorter and plainer. The
  prompt got a new version number, so every lesson records which
  wording produced it.
- **Evidence.** `packs/chaganti-gita-telugu/prompts/compose_v2.txt`,
  `question_v2.txt`.

---

## 2026-12-29 · Evals before the first email

### "Which model is latest?" has no answer in the API

- **Observation.** The owner asked whether the pipeline uses the latest
  model and how one would know. The catalogue lists 39 models by name
  and launch stage and nothing else: no release date, no ordering, no
  price. One model was listed and could not be called at all. A newer
  family refused the reasoning setting every older model required.
- **Lesson.** "Latest" is not a property you can read; "new since we
  last looked" is. Keep a copy of the list, compare, and report the
  difference. Whether the new model is better is a question for an
  eval, and whether it is usable is a question for a real call.
- **Lesson.** Pin the model by name, record it on everything it
  produces, and treat a change of model as a change like any other:
  measured before it merges.

### The first judge run found what a week of reading had not

- **Observation.** A second model was asked to check each sentence of
  the teacher's condensed passage against the source clips, for twelve
  real lessons. 194 sentences, none unsupported, eleven "partly": a
  general description of virtuous people turned into a biography of one
  named scholar; "a sign of hatred" sharpened into "the only way hatred
  arises"; a cupboard "useful only for phenyl" that acquired
  cockroaches. All eleven read as fluent, plausible and faithful.
- **Lesson.** Condensing is where meaning shifts. The shifts are small,
  confident and invisible to a reader who has not got the source open.
  A sentence-by-sentence judge with the source beside it is the only
  practical way to see them at volume.
- **Lesson.** The judge is a scorer, not an oracle. Two runs on the
  same lesson disagreed about borderline sentences, and a faster model
  in the same family passed everything. So a partly supported sentence
  counts half, only "unsupported" raises an alarm alone, the judge was
  tested with a planted false sentence before it was trusted, and its
  scores still need calibrating against the owner's own judgement.

### When evals run

- **Lesson.** A pinned model does not change overnight, so running the
  whole set daily measures noise. The triggers that matter: every
  lesson sent (a cheap check of that lesson), every change to a prompt
  or model (the full set, before merging), every newly discovered model
  (the full set, side by side, reported and never auto-switched), and a
  monthly run to catch slow drift.
- **Evidence.** `gita/evals/`, `docs/mvp_spec.md` §6.8.

---

## 2026-12-29 · A heading rename that became the lesson's structure

The owner read three lessons and asked for a deeper title than "A
question to carry". Asked for alternatives, the agent offered *mananam*,
the second of the three steps of Vedantic learning. She took the whole
frame instead of the one word: Shravanam (listening), Mananam
(reflection), Nididhyasanam (contemplation) now name the lesson's
sections, and the video link moved to the top of the listening.

Two things worth keeping. First, the structure was already there; the
lesson had been listening-then-question since the talk-led redesign, and
the tradition simply had names for it. Second, three names for five parts
forced a product decision the rename had hidden: what goes under
Nididhyasanam. The answer chosen was a fixed line, the same every day and
not written by the model, so the count of generated parts (M-8) did not
grow to fit a heading.

## 2026-12-29 · Twenty-nine ratings rewrote the question prompt

The owner rated 29 generated questions good, acceptable or poor: 14, 12
and 3. The grades mattered less than the sentences beside them. "I do
not understand what the question is asking me to think about." "Feels
very impersonal." "You do not fight desires." Each was a rule the prompt
did not have: name what to look at, leave his illustrations in the
passage, assume nothing about the reader.

Three things worth keeping.

- **The best label was a reaction, not a grade.** One question sent her
  from fear to what she was expecting. That paragraph became the prompt's
  statement of purpose, in place of a list of adjectives.
- **The first rewrite overcorrected.** Told to "ask what lies underneath"
  with fear as the example, the model asked about fear almost every time
  and turned questions into charges ("pampering", "pretending"). An
  example in a prompt is read as the pattern. The second draft named the
  failure and said why.
- **Her fix for a long sentence added a generated part.** A one-line
  thought before the question reads better, and it is one more sentence
  written in the teacher's name. So it came with its own check, a spec
  change, and a place in the faithfulness suite, rather than slipping in
  as formatting.
- **The eval caught it the same hour.** With the thought added, the
  suite went from no unsupported sentences to three, all thoughts, one of
  them contradicting him. A stricter prompt did not fix it. What did was
  moving the judge from a report into the path: a thought is shown only
  when the judge confirms it against his words, and otherwise the
  question stands alone. A prompt asks; a gate decides.

## 2026-12-31 · The first email found three things no test had

The job was deployed and lesson 1 went to the owner's inbox. Within
minutes she had three objections, and none of them was a bug.

- **Nothing introduced it.** The welcome email was in the September specs
  and had been cut from the MVP as "deferred". Cutting it looked free on
  paper. Opening a first lesson cold showed what it was for.
- **The verse was arbitrary.** The stretch was a general introduction, he
  names no verse in it, and the system attached 18.78 because it mentions
  Krishna and Arjuna. The matching had a threshold nobody had tuned, and
  the hand-check that would have tuned it was still on her to-do list. A
  feature that depends on a review that has not happened should be off
  until it has. It is off now: a verse appears only when he names one.
- **The question could not be followed.** It broke rules that were already
  in the prompt. Two days earlier the same thing had happened to the
  thought, and the fix then was a gate, a second model that must confirm
  it. The question had been left with a prompt alone. Same lesson, learned
  twice: **a prompt asks; a gate decides.**

The question gate was checked against her 29 ratings before it was
trusted. It rejected three of the four she had marked poor, including the
one that was sent, and passed most of what she had marked good. It also
rejected some good ones, which costs only a rewrite. The comparison is
rough, because those questions were written without a thought and the
passages had to be condensed again.

What made the day work was the order: deploy, send one, stop. The
schedule stayed off until she had read a real email in her own inbox.

## 2026-12-31 · From one agent to several, and fewer questions

By the evening of launch day the owner had been asked for a go-ahead about
a dozen times, and had watched one agent work through a queue in order.
She changed both.

- **The guardrails were loosened by her, in writing.** Merging, redeploying
  after a merge and small evaluation runs no longer wait for her. Emailing
  anyone else, new recipients, larger spends and anything touching a
  fidelity test still do. The agent drafted the wording; she approved it.
  An agent should not widen its own permissions, even when told the mood
  is "loosen up": the exact words matter and they are the owner's.
- **Parallel agents needed one refactor first.** Nearly every change touched
  one 1,100-line command file. Splitting it into a file per command was a
  single agent's task, and after it five agents could work without
  colliding. The agent that did the split also added a guard that fails any
  test which opens a network connection, because a stand-in that silently
  stops working is how a test suite starts emailing people.
- **Each agent got a brief it could be held to:** the goal, the files, what
  must not be touched, the checks to run, what to report. Their reports
  listed what they had not verified, which was the most useful part.
- **The reviewer still earned its place.** On the feedback and reminder
  work the review found fifteen real problems across two pull requests,
  most of them ways a person could have been emailed twice.
- **The design for what comes next was written by an agent that checked
  current documentation first** and listed what it could not confirm. The
  biggest unknown it found was the one the plan most depended on.

## 2027-01-02 · A reply with nowhere to go, and a gate that needed its own evidence

On the third morning the owner replied to the lesson email: the question
was poor. The reply sat unread. The job read the mailbox once a day, and
her own replies had no next step at all: a reviewer's reply was forwarded
to her, and hers went nowhere. Feedback had been built for the reviewer
and not for the person whose judgement the whole project rests on.

What changed the same day:

- **The mailbox is read every hour**, by a run that does nothing else.
- **Her reply is acknowledged**, once, naming the lesson and the part it
  was filed against, so she knows it landed.
- **Replies are listed beside what the lesson said**, and each is marked
  when it has been dealt with. A daily check reads new ones and proposes a
  fix as a pull request.
- **Nothing in an email changes the system by itself.** Mail can be forged
  or misread. A reply is evidence for a change that is proposed and
  reviewed, never an instruction.

She also simplified two things while it was being built. Her sister's
replies need not be forwarded to her, only stored. And a reviewer should
not have to work out how to give feedback: the note at the foot of the
lesson now offers four faces to pick from, then room for a few words.

**The gate had passed the question she called poor.** It assumed a strong
feeling in the reader, handed the passage's grand phrases back to her, and
joined two ideas into one sentence. A first, stricter prompt caught it and
also rejected seven of the fifteen questions she had rated good, because it
read every "What happens when you ...?" as an assumption about her. Her
ratings caught that before it shipped. The second version rejects the
lesson 3 question on two runs out of two, and three of the fifteen good
ones, against four for the old prompt.

The lesson: **a judge is a model too, and needs its own labelled
examples.** Without her thirty ratings the stricter prompt would have
looked like an improvement and made the lessons worse. Every reply she
sends is now one more example.

## Article outline (evolving)

Working title: *What a year of the Gita taught me about agents* (or less
grand). Themes, each mapping to entries above:

1. **Probe, then spec, then build.** The thirty-minute probe that deleted a
   pipeline.
2. **A spec is a conversation with a commit log.** Section-by-section
   review; reconcile requirements last; load-bearing sections.
3. **Green tests, real failures.** Why the first real call matters more
   than the hundredth mocked one.
4. **Provenance is a fidelity problem, not a licensing problem.** The
   GPT-edited "open" dataset.
5. **Humans are the eval set.** Reviewers who retire into tests; evals that
   track the model.
6. **Boring process, real leverage.** Tags over archive folders; trunk
   with deferred PRs; confirm-before-shared-state; memory files.
7. **When not to orchestrate, and the first time it paid off.** One agent,
   one conversation, until the work is parallel; then a single narrowly
   scoped reviewer sub-agent that found eighteen inconsistencies the author
   could not see.
8. **One reviewer is not enough, and neither is three by rule.** The
   owner, the author, and independent readers each catch a different
   class of error; the fix is a draft; stop on convergence, not on a
   count. The 81 → 35 → 27 → 13 → 11 → 4 → 3 curve, what each pass found
   in the previous pass's fixes, and why the loop converged on
   completeness rather than simplicity until a person stopped it.
9. **Serverless as habits, not a label.** Stateless, idempotent, cold-start
   aware, least-privilege, host-less observability; the design had all of
   them before anyone said the word. (Running thread; to be filled from
   implementation.)

10. **The spec that ate the project, and the inventory that rescued
    it.** Three months away, 3,600 lines of spec, no code; sizing the
    mechanism to the users who exist; files over services; what a
    software factory needs besides a spec and a reviewer.

11. **The human in the loop is the measuring instrument.** Six review
    findings from the bot, and the defect that mattered found by the
    owner listening to one clip; checks that trust the model's own
    output; removing a question the model cannot answer.

12. **Evals are how you answer "should we switch models?"** A catalogue
    with no dates; a judge that found eleven quiet distortions; scorers
    that need calibrating; triggers instead of a daily cron.

13. **Send one, then stop.** The first real email found three product
    problems in minutes that 484 passing tests and a 99% faithfulness
    score had not; a deferred feature that turned out to be the front
    door; an untuned feature that should have been off; a prompt asks, a
    gate decides, learned a second time.

14. **Loosening the reins on purpose.** A dozen go-aheads in a day; the
    owner rewrites the rules; why the wording stays hers; the one refactor
    that made parallel agents possible; briefs and honest reports.

15. **Feedback needs a destination.** A reply that sat unread; an hourly
    run, an acknowledgement and a list; email as evidence and never as an
    instruction; a stricter judge that her own ratings stopped from
    shipping too strict.

Open questions for the article: how much of the nuance is specific to a
solo project with a single owner; what changed once Greptile and the triage
loop were live; whether sub-agents earned their place in implementation.
