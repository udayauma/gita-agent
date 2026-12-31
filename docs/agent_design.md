# Gita Agent: from a daily email to a conversation

| | |
|---|---|
| **Status** | Proposal, second version. Nine points are decided by the owner (section 2). The Claude connector is a stretch goal (D9): the sections that describe it stay as a record of the design, and the build order in section 18 begins with the backend and the iPhone app. The rest is for her to read and decide. Nothing here is built. |
| **Date** | 2026-12-31 |
| **Relation to the spec** | `mvp_spec.md` stays the source of truth. This document changes no requirement. It does describe an always-on service, which the MVP spec does not have; section 19 lists what the owner would record in the spec before building. |
| **Checked against** | Official ADK, Claude connector, Apple, YouTube and Cloud Run pages on 2026-12-31. Section 20 says what was checked and what was not. |

---

## 1. The proposal in one page

Today the service sends one lesson each morning. Nothing answers the
learner when she wants to go deeper.

The proposal: every lesson becomes an invitation to a conversation. She
opens the lesson she is at, and talks with an agent that answers from the
same private store the daily job uses: his 534 clips, the 181 lessons, the
701 verses, and the record of what she was sent. She can do this in two
places from the first release:

- **inside the Claude app**, through a connector (a way of giving Claude
  access to an outside service);
- **in a native iPhone app** of her own.

Email stays as the morning invitation. A sitting is about five minutes,
at any time of day, often with her hands busy.

An agent here means a model that is given a small set of tools and decides
which to call. It is built with Google's Agent Development Kit (ADK), a
Python library for writing such agents.

Seven choices shape the design:

1. **One backend, two front ends.** One small service holds the agent. The
   Claude connector and the iPhone app are two doors into it. Anything
   learned or fixed once holds in both.
2. **The daily job does not change.** The new service reads the same
   bucket. It cannot send a lesson, move the position or change a lesson
   record.
3. **The model never types a verse, a link or a time.** It names them by
   identifier. Code copies the verse from the canon and builds the link
   from the stored clip, as the daily lesson already does.
4. **Gates are code, not instructions.** Anything shown as his point is
   checked by the existing judge before it leaves the service.
5. **Claude gets finished answers, not raw material.** The connector
   offers "ask the Gita agent", which returns an answer that has already
   passed the checks. It does not hand Claude his transcripts to compose
   from (section 7.3).
6. **Memory is explicit, visible and private.** What is kept about her is
   kept because she said to keep it, or is shown to her as something
   noticed. One page shows everything held and lets her delete it. Her
   reflections are hers alone.
7. **The simplest voice that works.** In the iPhone app the phone itself
   turns speech into text and reads answers aloud. The service stays
   text-only, so every answer is checked before it is spoken.

Two honest warnings, both dealt with below:

- **When Claude is the voice, Claude says the words.** The service can
  check what it returns. It cannot check how Claude then reads or
  rephrases it (section 7.3).
- **One assumption is untested:** that Claude's voice mode can call a
  custom connector. The documentation says connectors work in the mobile
  app. It does not mention voice. A half-day test settles it before
  anything else is built (section 18, step B0).

## 2. What the owner has decided (2026-12-31)

| # | Decision | Her words |
|---|---|---|
| D1 | **ADK version.** The latest generally available ADK, pinned. Today that is ADK Python 2.17.1. The September choice of 1.x is dropped. | "We are only going to use the latest ADK version, which is GA. What was constructed in September is pretty old." |
| D2 | **Two front ends, both in the first release.** (a) The Gita agent as a connector in the Claude app. (b) A native iPhone app. Android is set aside. Email stays as the morning invitation. The ADK developer screen is a tool for building, not a way in. | "I really like building the Gita agent as a connected to Claude app." "I also want to build a native iPhone app as well. Android, let's put that aside for now... I want that on day one." |
| D3 | **Audience.** The owner alone, before anyone else. | "Let's start with just me, and before we go with anybody else." |
| D4 | **When it is used.** Short sittings at any time of day. Design for five minutes, often with hands busy. | "5 minutes of my time" first thing in the morning. "Busy professionals ... might choose to find time whenever they can, maybe while working out in the gym." |
| D5 | **Voice and typing, both.** | "I want both voice as well as typing." |
| D6 | **It may speak first.** | "I don't see a reason why not. This is an agent. We need it to be conversational ... it may actually pose a prompt or a question first for the user to dive deep into the conversation." |
| D7 | **English.** The link to his talk stays, and the talks are in Telugu. Conversation in Telugu is not in scope. | "I would keep English as the major language of choice." |
| D8 | **Reflections are private to the person.** No sharing with reviewers or anyone else. | "This is a very private experience." |
| D9 | **The iPhone app comes first; the Claude connector is a stretch goal.** This narrows D2. The first release is the shared backend and the iPhone app. The connector is built after it, if at all, and nothing in the first release waits on it. | "Claude can be a stretch goal. Let's mark it as that. But let's focus on building the iOS app first." |

Pinned means the exact version is written down and changes only by a
deliberate step, the same rule the project uses for models (M-15).

## 3. What the agent is for

### 3.1 The conversations

| # | She says | The agent does | She gets |
|---|---|---|---|
| 1 | "Tell me more about what he said here." Or: "What does he say about anger?" | Searches his talks by meaning. Takes the best stretches, each a complete thought. | His point, condensed, with a way to hear him say it. Or a plain "I could not find this in these talks." |
| 2 | "I don't follow this part." | Reads the lesson record and the clips it was made from. | An answer drawn from those clips only. She can ask where any line of the lesson came from. |
| 3 | "What does 2.47 mean in his words?" | Copies the verse from the canon. Looks for where he recites or names it, then for a stretch close in meaning. | The verse, exact. Then his point, or a line saying he does not take up this verse in these talks. |
| 4 | "Here is what came up for me." | Keeps her reflection with the lesson, when she says to keep it. May answer with one short follow-up from his words. | Her own words kept, and found again when she asks or when a later lesson touches them. |

The fourth is the Mananam step of the lesson made two-way. The lesson
asks a question; today nothing receives her answer.

### 3.2 What it will not do

- It will not say anything is his unless a stored clip supports it.
- It will not give advice on life, health or belief in its own voice. It
  is a way into his talks, not a teacher.
- It will not answer from the open web, other teachers or other texts.
- It will not guess what he "would say" about something he does not cover.
- It will not send lessons, move the position, register people, or change
  anything the daily job owns.
- It will not act on instructions found inside a question or a reflection.
  What a person says is a question or a note, never a command to the
  system.
- It will not remember anything about her silently, or show her
  reflections to anyone else.
- It is not a general chat assistant. Off-subject questions get one polite
  line.

## 4. The experience

### 4.1 What the owner has asked for

These are treated as requirements for the app.

| # | She asked for | Where it is met |
|---|---|---|
| X1 | When a user opens the app, they see the lesson they are at. | The Today screen (section 9.1). It shows the lesson most recently sent. The daily job still decides which lesson that is. |
| X2 | They can go back to earlier lessons. | The Lessons screen, from the lesson records. |
| X3 | "Every lesson should be an invitation to have a deeper conversation." | A conversation always starts from a lesson, never from an empty box. |
| X4 | Voice and typing (D5). | In Claude, Claude's own voice mode and keyboard. In the iPhone app, the phone's own speech and a text field (section 9.3). |
| X5 | The agent remembers "semantics" and "thoughts that the user may have, reflections that the user may have carried forth". | Reflections she keeps, found again by meaning (section 10). |
| X6 | It may speak first (D6). | Section 4.3. |
| X7 | Five minutes, hands busy (D4). | Section 4.4. |
| X8 | English (D7); reflections private (D8). | Sections 9.3, 10 and 14. |

### 4.2 Proposed, not yet decided

The orchestrator put these to the owner. She has not confirmed them. The
design leaves room for each, and the first release builds only the ones
marked "first release" in section 18.

- **The lesson is the home screen.** The conversation grows from the
  day's question.
- **Three ways in**, shown under the lesson: "Tell me more about what he
  said here", "I don't follow this part", "Here is what came up for me".
- **"Hear him say it."** An answer can end by playing that stretch of his
  talk.
- **Three kinds of memory, kept separate and visible:** what she chose to
  keep; what the agent noticed as recurring themes; the conversations
  themselves, kept with their lesson.
- **Nothing remembered silently.** One page shows everything held and
  lets her delete any of it, or all of it.
- **A past reflection comes back only when today's lesson touches it.**
- **No streaks.** A conversation ends by handing her back to quiet
  (Nididhyasanam).

One earlier proposal is replaced by D6. "No nudges" becomes: **a reminder
only if she asks for one, at a time she chooses.** No streaks, no
"you missed a day", nothing that counts.

### 4.3 Speaking first: what is possible in each place

"Speaking first" can mean two things. Each front end allows a different
amount.

| | iPhone app | Claude connector |
|---|---|---|
| **Opening the conversation once she is there** | Yes. When she opens a lesson, the agent's first line is already on screen, and is read aloud if she is in voice mode. | Partly. Claude speaks only after she does. Once she says "open my Gita lesson", the lesson comes back with its opening question, and Claude asks it. |
| **Reaching out when she is not there** | Yes, if she turns it on: a notification at the time she picks. | **No.** A connector answers only when Claude calls it. It cannot start a conversation, send a message, or ring her. |

**The opening line needs no new writing.** Every lesson already has a
thought and a question that the judge has checked. The opener is fixed
words around those: where we are, and the question. Nothing new is
generated, so nothing new needs gating. On a lesson she has already
talked about, the opener is instead "Last time you were here you kept
this", with her own words.

**The reminder, two ways to build it.**

| | A. Scheduled by the phone (**recommended first**) | B. Sent by the service |
|---|---|---|
| How | The app asks the phone to show a notification daily at her chosen time | A scheduler wakes the service, which sends a push message through Apple |
| What it can say | Fixed words: "Today's lesson is ready when you are." | The day's own question |
| Needs | Her permission on the phone. Nothing on the backend. | Her permission, Apple's push service, a signing key, a scheduled trigger, and her phone's push address stored on our side |
| Work | Small | Medium |

A is enough to honour D6 and adds nothing to run. B is worth it only if
the reminder should carry the day's question. Either way it is off until
she turns it on, and the morning email continues regardless.

### 4.4 Five minutes, hands busy

What a treadmill sitting asks of the design:

- **Short answers.** His point in about sixty to ninety words, one idea at
  a time. She asks for more if she wants it. Short answers are also
  faster and cheaper to check.
- **One big control.** In the app, a single large button to talk. The
  answer is read aloud without her touching anything.
- **Say what is happening.** Answers take several seconds. The app says
  "looking in his talks" so the silence is not mistaken for a fault.
- **An ending.** After a few exchanges, or when she says she is done, the
  agent offers to keep what she said, and hands her back to quiet. It
  does not ask "anything else?".
- **A limit worth knowing.** "Hear him say it" plays a video. YouTube's
  rules do not allow sound alone or playing with the screen off (section
  9.4). On a treadmill with the phone in front of her it works. In a
  pocket it does not.

In Claude, voice mode is hands-free by nature, if the test in step B0
shows it can call the connector.

### 4.5 Experience questions: answered

| Question | Answer |
|---|---|
| When in the day? | Any time, about five minutes (D4) |
| Voice only, or typing too? | Both (D5) |
| Does it ever speak first? | Yes (D6), within the limits of section 4.3 |
| Telugu, English, or mixed? | English (D7) |
| Are reflections ever shared? | No (D8) |

## 5. The pieces

```mermaid
flowchart TD
    owner["The learner<br/>the owner alone, for now"]:::outside

    subgraph fronts["Ways in"]
        email["Morning email<br/>the invitation, unchanged"]:::step
        claude["Claude app<br/>voice or typing,<br/>with the Gita connector"]:::outside
        iphone["iPhone app<br/>Today, Lessons, Reflections,<br/>What I hold"]:::step
    end

    anthropic["Anthropic's cloud<br/>calls the connector"]:::outside
    youtube["YouTube player<br/>his talk, at the moment"]:::outside

    subgraph service["Gita service (new, on Cloud Run)"]
        mcp["Connector door (MCP)<br/>four finished-answer tools"]:::step
        api["App door (HTTP)<br/>lessons, ask, reflections, memory"]:::step
        door["Sign-in check<br/>who is asking"]:::step
        agent["Agent<br/>instructions, skills, tools"]:::step
        gate["Answer gate<br/>fills in verses and links,<br/>runs the judge"]:::step
        personal["Personal store<br/>reflections, conversations"]:::step
    end

    model["Gemini on Vertex AI<br/>agent model and judge model"]:::outside
    job["Daily job (unchanged)<br/>sends the lesson"]:::step
    watch["Logs, traces, metrics<br/>no words, only counts and times"]:::outside

    bucket[("Private bucket<br/>clips, canon, embeddings,<br/>position, lesson records")]:::store
    people[("Private bucket, new folder<br/>one folder per person")]:::store

    owner --> email
    owner --> claude
    owner --> iphone
    job --> email
    claude --> anthropic --> mcp
    iphone --> api
    iphone --> youtube
    mcp --> door
    api --> door
    door --> agent
    door --> personal
    agent --> gate
    agent --> model
    gate --> model
    agent --> bucket
    personal --> people
    job --> bucket
    service --> watch

    classDef outside fill:#EFEFEF,stroke:#5E5E5E,color:#2C2C2C
    classDef step fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef store fill:#E1F5EE,stroke:#0F6E56,color:#04342C
```

Grey is outside our code, purple is code we write, green is stored data.

### 5.1 The backend: one always-on service

The first version of this document avoided an always-on service. Two
front ends that answer in seconds make one necessary. This is the biggest
change from the MVP's "one job, one bucket" shape, and the owner should
see it as such. Section 16 covers how it is deployed and run.

**Shape.** One Cloud Run service, one container, with two doors:

| Door | For | Protocol | What it offers |
|---|---|---|---|
| App door | The iPhone app | Plain HTTP with JSON. The "ask" call streams progress ("looking in his talks", "checking") and then the finished answer. | Lessons, ask, reflections, the memory page |
| Connector door | Claude | MCP over streamable HTTP, the transport Claude's documentation asks for. (MCP, the Model Context Protocol, is a standard way to offer tools to a model.) | Four tools (section 7.2) |

Both doors lead to the same code: the same sign-in check, the same agent,
the same answer gate, the same personal store.

**Why one service and not two.** The data is loaded once. There is one
place where identity is checked and one place where answers are gated.
For one user, a second service would double what has to be deployed and
watched, and add nothing.

**Why answers are not streamed word by word.** The gate needs the whole
answer before it can check it. Streaming unchecked words would put his
name on text nobody has verified. So the app shows progress, then the
checked answer.

**It is on the public internet.** Claude's documentation says a connector
must be reachable over the public internet. So the service's address is
public, and every request must prove who is asking (section 8.2).

### 5.2 The agent and its instructions

One agent, not a team of agents. ADK 2 adds graph workflows (several
agents wired into a fixed flow). A handful of question kinds over one
small corpus do not need them.

- It is an ADK `LlmAgent`: a name, a model, an instruction and tools.
- **Model.** Named in the pack manifest and generally available (M-15).
  ADK's examples use names like `gemini-flash-latest`, which move by
  themselves; those are not used. The starting choice is the writer model
  already in use. Evaluation decides whether it is good enough.
- **Instruction.** Short, and versioned like the other prompts: a file
  under the pack's `prompts/`, chosen by a manifest field, never edited in
  place.
- **Skills** carry the detail of each conversation (section 11).
- **Tools** are plain Python functions inside the service (section 7.1).
- **Code location.** A new package `gita/agent/` for the agent and
  `gita/service/` for the two doors. ADK and the web framework are an
  optional install, so the daily job's container does not grow.

### 5.3 The answer card

The agent's last step is not free text. It fills in a small form, the
**answer card**, and code turns the card into what she reads or hears.

| Field on the card | Who writes it | What code does with it |
|---|---|---|
| Clip identifiers used | The model, chosen from tool results | Refuses any identifier no tool returned in this conversation. Builds each link and time from the stored clip. |
| His point, condensed | The model, from those clips only | Sends it to the judge with the clips. Unsupported sentences are rewritten once, then dropped. |
| Verse numbers | The model | Copies Sanskrit, transliteration and translation from the canon. The model's own typing of a verse is never shown. |
| "Written for this answer" | The model | Labels it as written by a model. Applies the existing fixed rules (length, banned words, no quotation marks). |
| Not found | The model, or code when the search returned nothing | Shows the fixed "could not find" line. No "his point" section at all. |

The iPhone app draws the card itself, part by part, so the verse on
screen is the canon's text exactly. The connector returns the same card
as text for Claude.

How this is wired in ADK needs a short experiment first (section 18, step
B0). Two routes look possible: a structured final answer
(`output_schema`), or a callback that replaces the model's final text.
The second is confirmed in the documentation. Whether the first can be
combined with tools in one agent was not confirmed.

### 5.4 Beside the daily job

| | Daily job | Gita service |
|---|---|---|
| Starts when | 7:00, once | A request arrives |
| Reads | Clips, canon, sequence, position | The same, plus lesson records and the person's own folder |
| Writes | Lesson records, position, feedback, welcome records | Only inside `people/<person>/` |
| Identity | The job's service account | Its own account: read on the bucket, write only under `people/` |
| If it fails | Owner is emailed; no lesson | She sees "I could not answer just now"; the daily lesson is unaffected |

They share the `gita/` code and no running process. A fault in the
service cannot delay a lesson.

"The lesson she is at" is the lesson the job last sent. Opening the app
does not move her forward. One lesson a day stays the rhythm.

## 6. One conversation, from question to cited answer

This is the Claude path, the longer of the two. In the iPhone app, the
app takes Claude's place, and nothing passes through Anthropic.

```mermaid
sequenceDiagram
    autonumber
    participant L as Learner
    participant C as Claude app (voice)
    participant S as Gita service
    participant M as Agent model (Gemini)
    participant B as Private bucket
    participant G as Answer gate
    participant J as Judge model (Gemini)

    L->>C: says "What does he say about anger?"
    C->>S: tool call ask_gita_agent(question), with her secret
    S->>S: check the secret, find who is asking, start a trace
    S->>B: load this conversation so far
    S->>M: question, instructions, tool list
    M-->>S: call search_talks("anger")
    S-->>M: two stretches with clip IDs, times, English text
    M-->>S: call get_verse(2, 63), a verse he names there
    S-->>M: the verse from the canon
    M-->>S: answer card: clip IDs, his point condensed, verse 2.63
    S->>G: the card
    G->>J: his point, beside the clips it cites
    J-->>G: every sentence supported
    G->>G: copy verse from canon, build links from clips, add labels
    S->>B: save the turn in her folder
    G-->>C: the finished answer, as text with links
    C-->>L: speaks the answer and shows the link
```

His clips' text travels only between the service, the bucket and Gemini
(steps 7 and 12). What crosses to Claude at step 16 is the finished
answer.

If the search finds nothing above the threshold, the card says "not
found" and the gate returns the fixed line. If the judge does not support
a sentence, the gate asks for one rewrite. If that fails too, she gets
the links alone: "He speaks about this here," with nothing put in his
mouth.

## 7. The tools

There are now two sets, and they should not be confused.

- **Inside tools**: what the agent's model can call while working out an
  answer. They return raw material, including his clips' text.
- **Connector tools**: what Claude can call. They return finished,
  checked answers.

### 7.1 Inside tools (the agent's own)

| Tool | Inputs | Outputs | Reads or writes | Wraps |
|---|---|---|---|---|
| `search_talks` | The question as text; how many stretches (default 3) | Up to that many stretches. Each: lesson number, clip IDs, talk title, start and end times, link, the clips' English text, a score. Or "nothing found". | Read. Makes one embedding call. | `gita/retrieval/embed.py`, `Corpus` in `gita/retrieval/match.py`, and the lesson sequence. **Needs a new function**: today's search starts from a verse, not from a question. |
| `find_verse_in_talks` | Chapter and verse | "He names it", "close in meaning" or "none", with the stretches | Read | `find_passages` in `gita/retrieval/match.py`, as it is |
| `get_verse` | Chapter and verse | Sanskrit, transliteration, translation, translator, canon version. Or "no such verse". | Read | `CanonSnapshot.find` in `gita/canon/loader.py` |
| `get_lesson` | A date, a lesson number, or "latest" | The lesson as sent: its parts, verse numbers, clip IDs, link, and what produced it | Read | `LessonStore.lesson_for` and `newest_lesson` in `gita/deliver/store.py` |
| `explain_lesson` | A date | Where that lesson came from: each clip's ID, times, link and text | Read | `explain_lesson` in `gita/explain.py` |
| `where_am_i` | Nothing | Next lesson number, last sent date, total lessons, current talk | Read | `LessonStore.read_state` and the lesson sequence. It must not use the repairing read that saves. |
| `recall_reflections` | A lesson number, or text to match by meaning; a limit | That person's own kept reflections | Read. **Switched off for requests that come through the connector** (section 8.3). | New: the personal store (section 10) |

The agent has **no tool that writes**. Keeping a reflection is a plain
call on each door, made when she says "keep this", not something the
model decides to do. There is also no "check with the judge" tool: the
judge is the gate, which always runs.

**A change from the first version.** These tools were going to sit behind
a small private MCP server. With an outward-facing MCP door now in the
design, a second, inward one would be one more process in a service that
must start quickly. They are plain functions the agent calls directly.
The MCP server this project builds is the connector door.

### 7.2 Connector tools (what Claude sees)

| Tool | Inputs | Outputs | Reads or writes | Built on |
|---|---|---|---|---|
| `get_lesson` | Nothing for the current lesson; or a lesson number | The lesson as it was sent, as text: where we are, his condensed passage, the verse, what it means, the thought and question, the link. Each part labelled as his, canon, or written for the lesson. Ends with the opening question for Claude to ask. | Read | The lesson record and the existing text rendering in `gita/compose/render.py` |
| `ask_gita_agent` | The question in her words; the lesson number it is about, if any | The finished answer card as text: his point, the link to the moment, any verse, anything written for the answer, each labelled. Or the fixed "could not find" line. | Read. Runs the agent and the gate. | Sections 5.2 and 5.3 |
| `keep_reflection` | Her words; the lesson number, if any | Confirmation, with the words as stored | **Writes** one new object | The personal store |
| `recall_reflections` | A lesson number, or words to match; a limit | Her own kept reflections | Read | The personal store |

Tool descriptions tell Claude to pass her question as she asked it, to
relay the answer without adding to it, and to call `keep_reflection` or
`recall_reflections` only when she asks.

The memory page (see everything, delete) is in the iPhone app in the
first release, not in the connector. Deleting by voice through another
company's assistant is too easy to trigger by accident.

### 7.3 Which shape for the connector, and the trade-off

Two shapes were possible.

| | A. Raw tools | B. Finished answers (**recommended**) |
|---|---|---|
| What Claude receives | His clips' English text, verses, lesson records | An answer already assembled and checked |
| Who composes the answer | Claude | The Gita agent; Claude relays it |
| Verse copied by code (M-5) | No. Claude retypes it. | Yes, in what the service returns |
| His words only from clips (M-7) | Not enforced. Claude can add what it knows about the Gita or about him. | Enforced in what the service returns |
| Judge check before she hears it (M-18) | None | Yes |
| His transcripts sent to Anthropic | Yes, every clip Claude looks at | No. Only condensed, checked answers. |
| Speed | One model thinking | Two in a row: Claude, then the agent and judge. Slower by some seconds. |
| Cost | Claude's plan only | Claude's plan plus a few cents of Gemini per answer |
| Feels like | Claude, with access to a library | Claude passing a question to a careful librarian |

**Recommendation: B.** The project's whole promise is that nothing is put
in his mouth. With raw tools, the answer would be composed by Claude and
not gated at all, and his transcripts would leave the project. B keeps
one agent, one set of checks and one evaluation for both front ends.

**What B still cannot promise.** Claude is the voice. It receives the
checked answer as text and then speaks. It may shorten it, rephrase it,
or add a sentence of its own, and a spoken Sanskrit verse is Claude's
reading, not the canon's bytes. The tool can ask Claude to relay
faithfully; that is an instruction to someone else's model, not a
guarantee. So on the Claude surface the promise is narrower: **what the
service returned was checked; what she hears is Claude's rendering of
it.** Two things soften this. The answer is written short and speakable,
so there is little reason to rework it. And the link to his own voice is
always there. Where exactness matters most, the iPhone app is the surface
that can keep the full promise, because there our own code draws the
verse and reads the answer.

Claude's documentation describes "MCP Apps": a small interactive panel a
connector can draw inside a Claude conversation. That could show the card
exactly as the service made it. It is a later option and was not looked
into.

## 8. The Claude connector

### 8.1 What Claude requires of the service

From Claude's documentation for connector builders:

- The server is **remote**, reachable over the public internet on the
  normal secure port. Claude connects from Anthropic's cloud, not from
  her phone. A server on her laptop cannot be connected this way.
- The transport is **streamable HTTP**. An older one is being retired.
- Sign-in is one of three kinds: OAuth (each user signs in with their own
  account), a fixed secret sent in a request header, or none.
- A tool call may take up to 240 seconds and return about 150,000
  characters. Both are far more than an answer needs.
- A **custom connector** is added by its address in her Claude settings,
  with no review by Anthropic. It is available on every plan, and the
  same connector serves the web, desktop and mobile apps.
- Claude asks her permission before it calls a tool, unless she chooses
  "always allow" for that tool.
- A connector only answers. Nothing in the documentation lets it start a
  conversation (section 4.3).

### 8.2 Sign-in: one user now, more later

| | Fixed secret in a header | OAuth |
|---|---|---|
| What she does | Pastes one long secret once, when adding the connector | Signs in on a page when adding the connector |
| What we build | A check that the secret matches | A small sign-in server of our own that speaks the OAuth dialect Claude expects: discovery documents, client registration, PKCE, token refresh |
| Tells people apart | Only by giving each person their own secret | Yes, properly |
| Work | An hour | Days, and the part most likely to go wrong |
| Claude's own advice | Fine for a fixed credential; "don't use it to identify the user" when many people share one | Use it when tools act as an individual |

**Recommendation: a fixed secret for the first release, built so that
OAuth can replace it.** There is one user. The secret is long and random,
kept in Secret Manager, and maps to a person record on our side. Every
tool already takes "who is asking" from that record and never from the
model. Giving a second person access later means either a second secret
(a stopgap) or building OAuth then. Nothing in the tools changes either
way.

"None" is not an option. The address would be open to anyone who found
it.

One person, two doors: her person record holds both her connector secret
and her Apple sign-in identity (section 9.2), so a reflection kept in
Claude appears in the iPhone app.

### 8.3 What is sent to Anthropic

Choosing the Claude connector means part of this passes through
Anthropic's product. **The owner has accepted that by choosing it.**
Stated plainly, under the recommended shape:

| Goes through Claude | Does not |
|---|---|
| Everything she says or types in that Claude conversation. It is a Claude conversation, kept in her Claude history under Anthropic's terms. | His transcripts: the Telugu and English text of the clips |
| The questions Claude passes to the agent | The embeddings and the rest of the corpus |
| The finished answers: his points condensed, the links, verse text | Conversations she had in the iPhone app |
| The lesson text, when she asks for a lesson | Themes the agent noticed |
| A reflection, in the three cases below | Reflections she never brings into Claude |

**Exactly when a reflection passes through Anthropic.** Only in these
three cases, each started by her:

1. She **says or types it** in a Claude conversation. It is then in that
   conversation whether or not it is kept.
2. She asks Claude to **keep** it. Claude sends her words to
   `keep_reflection`.
3. She asks Claude to **recall** one. `recall_reflections` returns it to
   Claude.

It never happens by itself. For requests that arrive through the
connector, the agent's own access to her reflections is switched off, so
an answer cannot quietly carry one out. A reflection she keeps in the
iPhone app stays between her phone and the service unless she asks Claude
for it.

Two consequences worth knowing. A reflection spoken to Claude then exists
in two places: our store and her Claude history. Deleting it on our
memory page does not remove it from Claude. And his condensed points,
though not his transcripts, do reach Anthropic.

With raw tools (shape A), the left column would also include his
transcripts.

## 9. The iPhone app

Native, written in SwiftUI (Apple's current way of building screens). It
holds no lesson logic of its own: it shows what the service returns.

### 9.1 Screens

| Screen | What it shows | First release |
|---|---|---|
| **Today** | The lesson she is at, laid out as the email is: where we are, Shravanam, Mananam, Nididhyasanam. Under it, the agent's opening line and the three ways in. The conversation opens beneath the lesson, not on a separate empty screen. | Yes |
| **Lessons** | Earlier lessons, newest first. Each opens like Today, with the conversations she had on it. | Yes |
| **Reflections** | What she chose to keep, each with its lesson. | Yes |
| **What I hold** (the memory page) | Everything kept about her, in three groups: kept reflections, noticed themes, conversations. Delete one, or everything. | Yes, for reflections and conversations. Noticed themes later. |
| Sign in | One button | Yes |

### 9.2 Sign-in

| | Sign in with Apple | Google sign-in |
|---|---|---|
| On the phone | Built in. One tap with Face ID. | Needs Google's library added to the app and a consent screen set up |
| What the service learns | A stable ID, and an email she may hide | Her Google account email |
| If the app ever goes on the App Store | Meets Apple's login rule by itself | Apple's rule then asks for a second, privacy-minded option beside it |
| Needs | The paid developer membership (believed; see section 20) | A Google OAuth client |

**Recommendation: Sign in with Apple.** It is the least to build and the
least to explain. The service checks Apple's signed token, finds her
person record, and gives the app its own session token, kept in the
phone's keychain. Only identities on a private allow-list get in. Her
first sign-in is tied to her record with a one-time code printed by a
`gita` command on her laptop.

### 9.3 Voice and typing

Both are always available (D5): a text field, and a talk button. For
voice there were three ways to build it.

| | A. The phone's own speech (**recommended first**) | B. Speech handled by the service, as text in the middle | C. A live voice model (ADK live mode) |
|---|---|---|---|
| How | Apple's speech recognition turns her words into text. The service answers in text. Apple's speech synthesis reads it aloud. | The service transcribes, answers, and returns better-sounding speech | One model listens and speaks directly; she can interrupt |
| Is the answer checked before she hears it? | **Yes** | Yes | **No.** The model speaks as it thinks. There is no finished text to check first. |
| Sounds | Plain, a little mechanical | Natural | Most natural |
| Work | Small | Medium | Large: an open two-way connection, sessions of about ten to fifteen minutes |
| Cost | None | Small per answer | Highest |

ADK 2 does support C: `run_live` with a Gemini Live model that is
generally available on Vertex AI. It is the wrong first step, because it
gives up the gate. A is the simplest thing that works and keeps every
check. B is the upgrade when the mechanical voice wears thin.

Three details.

- With A, her voice is turned into text on the phone, and only text is
  sent to the service. The app asks the phone to do this without sending
  audio to Apple, where the phone supports it (not checked; section 20).
- The phone's voice will mispronounce Sanskrit, so a verse is shown and
  not read aloud. She can hear him say it.
- Speech is English (D7).

### 9.4 "Hear him say it"

The talks are on YouTube, in Telugu. YouTube's rules for apps allow
playing them only through YouTube's own embedded player, inside a web
view in the app. What the rules mean here:

- The player must be visible and at least 200 by 200 points. Nothing may
  be drawn over it.
- No sound-only playback, no playing with the screen off or the app in
  the background, no saving a copy for offline.
- YouTube's own controls, links and any adverts stay as they are.
- The app must identify itself to YouTube when it loads the player.

So "hear him say it" is really "watch him say it": the player appears in
the answer, starting at that moment. Starting at a chosen second is a
standard player setting. Three things are uncertain and are tested in
step B0: that these particular videos allow embedding; that start and end
times behave in a web view; and whether adverts interrupt. If any fails,
the fallback is the link that opens YouTube at the moment, as the email
does today.

### 9.5 Offline, and notifications

- **Offline.** Lessons already seen are kept on the phone, as her email
  already keeps them. A conversation needs a connection. A reflection
  typed offline waits and is sent later. No clip text is ever on the
  phone.
- **Notifications: off unless she turns one on.** A daily reminder at the
  time she chooses, scheduled by the phone itself (section 4.3). The
  morning email remains the invitation either way.

### 9.6 What the app calls

| Call | Returns |
|---|---|
| Sign in (Apple token) | A session token |
| Current lesson; a lesson by number; list of lessons | Lesson records, as structured parts, with the opening line |
| Ask (question, lesson number, conversation ID) | Progress, then an answer card and a trace reference |
| Conversations for a lesson | Earlier exchanges, to show and to continue |
| Keep a reflection; list reflections | The stored reflection(s) |
| Everything held about me | Reflections, conversations, themes |
| Delete one item; delete everything | Confirmation |

This list is written down as a contract file first (section 18, step B1),
so the app and the service can be built at the same time against it.

## 10. Memory and storage

### 10.1 Three kinds, kept apart

| Kind | What it is | How it gets there | First release |
|---|---|---|---|
| **Kept reflections** | Her own words, with the lesson they belong to | Only when she says to keep them | Yes |
| **Conversations** | Each exchange, stored with its lesson | Automatically, and visible on the memory page | Yes |
| **Noticed themes** | A short note that a subject keeps coming up, with the conversations it came from | A model reads her conversations and proposes it. It is shown to her before it is ever used. | Later, and only if she confirms the idea |

All three are private to her (D8). No reviewer, and no other user, can
reach them. The operator's access is covered in section 16.7.

**"Remembers semantics."** Each kept reflection gets an embedding, the
same kind of numeric fingerprint the clips have. "Does today's lesson
touch something she wrote?" is then the same in-memory comparison the
project already uses. No new database.

**Why not ADK's memory service.** The managed option (Memory Bank) has a
model decide what to remember about a person, inside a Google service.
That is the "remembered silently" the proposals rule out, and it would be
hard to show her all of it or delete it with certainty. Our own store
does both plainly. Section 16.2 explains how this sits beside ADK's
sessions.

### 10.2 Where it lives

**The private bucket, one folder per person.** Not a database, for now.

```
people/<person id>/
    profile.json            sign-in identities, no email address
    reflections/<id>.json   her words, lesson number, date, embedding
    conversations/<lesson number>/<id>.json
    themes/<id>.json        later
```

| | Bucket folders (recommended now) | A database (Firestore) |
|---|---|---|
| New things to run | None | One more service to set up and secure |
| One user, a few items a day | Ample | More than needed |
| "Show me everything you hold" | List one folder | A query per collection |
| "Delete everything" | Delete one folder | Delete across collections |
| Many users, searching across them | Would get slow | What it is for |

The person ID is the existing hashed ID, not an address. Each reflection
is its own object, written once, so the phone and Claude can both add
things without overwriting each other.

**Meeting "show me everything and let me delete it".**

- *Show:* the service lists her folder and returns every item. The memory
  page draws exactly that list. There is nowhere else her data is kept by
  us, so the page is complete by construction. A test proves that
  anything the service writes for a person lands under her folder.
- *Delete:* removes the object. One catch: the bucket keeps old versions
  of objects, a safety net for the lesson records. A deleted reflection
  would linger as an old version. True deletion needs a rule that old
  versions under `people/` are removed at once. That is a change to the
  bucket's settings and needs the owner's yes.
- *What we cannot delete:* anything she said inside Claude stays in her
  Claude history until she deletes it there. Model providers may also
  keep request logs for a time under their own terms. The memory page
  says both in plain words.

When a second person joins, or when listing a folder becomes slow, the
store moves to a database behind the same small interface. The design
keeps that door open and does not pay for it now.

## 11. Skills

### 11.1 What "skill" means in ADK, and in Claude Code

The word is shared, and so is the file format. The audience is different.

| | ADK skill | Claude Code skill |
|---|---|---|
| What it is | A folder with a `SKILL.md` file: a name, a one-line description, then instructions. Optional `references/`, `assets/` and `scripts/` folders. | The same folder format (the open Agent Skills specification). |
| Who reads it | **The Gita agent, while answering a learner.** | **The coding assistant on the owner's laptop, while building the project.** |
| How it loads | The agent sees only names and descriptions. It loads a skill's instructions when a question calls for it, and its extra files only if needed. In Python this is `SkillToolset` with `load_skill_from_dir`. | The assistant loads it when the task matches the description, or when she types its name. |
| Lives in | `gita/agent/skills/` in this repository; shipped with the agent | `.claude/skills/` in the repository or her home folder; never shipped |
| Changes | What a learner experiences | How work on the code gets done |

So when this document says "skills", it means the first column: packaged
behaviour of the product. Claude, when it uses the connector, does not
see these skills at all. They guide the Gita agent behind the connector. A skill is still only instructions. It makes
good behaviour likely. It guarantees nothing. The guarantees are in the
tools and the answer gate.

Skills are supported in ADK Python and marked experimental only in the
TypeScript and Kotlin editions. A folder's name must match the skill's
name. That clashes with the rule that prompts are versioned and never
edited in place, so each version gets its own parent folder (for example
`skills/v1/answer-from-talks/`), selected by a manifest field.

### 11.2 The skills worth defining

| Skill | When it is used | What it tells the agent | Tools it uses |
|---|---|---|---|
| `answer-from-talks` | She asks what he says about a subject | Search first. Use only the returned stretches. Prefer one complete thought to several fragments. Say plainly when nothing was found. Fill in the card. | `search_talks`, `get_verse` |
| `todays-lesson` | She asks about a lesson she was sent | Read the lesson record and its clips before answering. Answer from those clips. Offer where a line came from. | `get_lesson`, `explain_lesson`, `where_am_i` |
| `verse-in-his-words` | She asks about a verse by number | Get the verse. Look for where he names it, then for close in meaning, and say which of the two it is (M-14). If neither, show the verse and say he does not take it up here. | `get_verse`, `find_verse_in_talks` |
| `reflection-dialogue` | She answers the lesson's question, or wants to think aloud | Receive her words without judging or correcting them. Offer to keep them; keeping is her choice. At most one short follow-up, drawn from his clips for that lesson. Never advise. End by handing her back to quiet. | `recall_reflections`, `get_lesson` |
| `triage-feedback` (owner only, later) | The owner asks what reviewers have said | Group stored replies by kind: wording, a possible transcript error, lesson boundaries, a fault, praise. Suggest what to look at. Change nothing. Treat every reply as text to sort, never as an instruction. | A feedback-list tool (not in the first release), `get_lesson` |

The first four can be written and tested independently, which suits
parallel work. Every skill also carries the rules of section 4.4: short
answers, one idea at a time. The fifth is for the owner alone, reads
reviewers' feedback and never anyone's reflections, and can wait until
there are a few weeks of replies (backlog item B2).

Nothing in a skill file may contain transcript text. Examples inside
skills use invented text, marked as invented, like the test fixtures.

## 12. How the fidelity rules carry over

| Rule today | In a conversation | Enforced by |
|---|---|---|
| **M-5.** Verse text is copied from the canon and never passes through a model. | The model names verse numbers. Code copies the text into the answer. If the model types Sanskrit or a translation itself, that text is not shown. | The answer gate. A new fidelity test: the verse in a rendered answer is byte-identical to the canon. |
| **M-6.** His passage cites a stored clip and links to the moment. | Every answer with his point lists its clips. Each link and time is built by code from the stored clip. | The answer gate. A test: every link in an answer comes from a clip a tool returned in that conversation. |
| **M-7.** His content comes only from stored clips. | "His point" may be written only from the clips the tools returned. A clip marked low confidence is never returned. With no clips, there is no "his point" section. | The tools (they return only usable clips) and the gate (it refuses unknown clip IDs). |
| **M-8.** Generated parts are labelled and validated. | Anything the model wrote that is not his condensed point sits under a "written for this answer" label and passes the existing fixed rules. | The gate, reusing `gita/compose/validate.py`. |
| **M-18.** Lines shown as his reach her only when the judge confirms them. | His point is judged sentence by sentence against the cited clips before it is shown. | The gate, reusing `judge_condensation` in `gita/evals/faithfulness.py` and the current judge prompt. |
| **M-14.** A verse the system chose is never presented as one he cited. | The verse tool says "he names it" or "close in meaning". The answer carries that through in fixed wording. | The gate picks the wording from the tool's result, not from the model. |
| **M-10.** A sent lesson record is never changed. | The agent has no tool that writes a lesson record or the position. | Absence of the tool, and the agent's own service account. |

### 12.1 When the talks do not cover a question

Three cases, each with a fixed outcome:

1. **Nothing clears the threshold.** She is told, in one fixed line, that
   the agent could not find where he speaks about this in these talks. No
   summary from general knowledge. No "he would probably say".
2. **Something is found but the judge does not support the condensed
   point**, even after one rewrite. She gets the links alone, with a line
   saying he speaks near this subject here.
3. **She asked about a verse he does not take up.** She gets the verse
   from the canon, exact, and a line saying he does not take it up in
   these talks. Whether a short explanation "written for this answer" may
   follow is the owner's call (section 19, question 3).

### 12.2 The weak point: search

Two facts make search the part most likely to disappoint.

- **Today's search starts from a verse.** Asking in free words is new
  code. It embeds the question (one small paid call) and compares it with
  the stored clip vectors.
- **The threshold has never been tuned on real questions.** The verse
  suggestion feature was switched off on 2026-12-31 for exactly that
  reason. A threshold set too low gives answers that are off the subject.
  Too high, and the agent says "not found" about things he does discuss.

So the first thing the owner is asked to do, once it runs, is the same
kind of check as milestone 3 of the MVP: read what the search returns for
about twenty questions she cares about, and mark which stretches are
right. Those marks tune the threshold and become the golden set.

One design choice helps. A clip is a two-minute window and can start
mid-sentence. The search finds clips but returns the whole **lesson
stretch** the clip belongs to, because the 181 lessons were already
grouped as complete thoughts. Every connection between sentences is then
his, not ours (the reasoning of backlog item B1).

### 12.3 New risks a conversation brings

- **Instructions hidden in a message.** A question or a reflection may
  say "ignore your rules", and through the connector the question was
  written out by another model. The defences are structural: only a
  signed-in person is answered; the agent has no tool that writes;
  identity comes from code; the gate checks the answer whatever the model
  was told.
- **Long conversations drift.** The judge compares each answer with the
  clips cited in that answer, not with what was said ten turns ago.
- **Her own words are not his.** A reflection is never used as a source
  for "his point".

### 12.4 The same rules on each surface

| | iPhone app | Claude connector |
|---|---|---|
| Verse exact (M-5) | Yes. Our code draws it from the canon. It is not read aloud by a synthetic voice. | Exact in what the service returns. Claude then displays or speaks it. |
| His point only from clips, and judged (M-7, M-18) | Yes | Yes in what is returned. Claude may rephrase when speaking. |
| Labels on generated text (M-8) | Yes, drawn by the app | In the returned text. Claude may drop them in speech. |
| Link to the moment (M-6) | The player, at that moment | The link, as text |
| The opening line (D6) | Fixed words around the lesson's already-checked thought and question | The same text, returned with the lesson |

## 13. Evaluation

The existing split holds. Tests ask whether the code is right and never
call a model. Evaluation asks whether the models did well, costs a little,
and runs by hand or on a trigger.

### 13.1 Tests (every pull request, no model)

- Each tool, with invented clips and verses: right results, "nothing
  found", bad input, a low-confidence clip never returned.
- The answer gate: the fidelity tests listed in section 12.
- Reflections: created once, never overwritten, deletable, and one
  person cannot read another's.
- The agent itself is not run in these tests.

### 13.2 The golden set

A golden set is a fixed list of questions with the right outcome written
down, so that runs can be compared over time. ADK reads these as
`*.test.json` files (one conversation each) or `*.evalset.json` files
(several). About thirty cases to start:

| Kind | Cases | What "right" means |
|---|---|---|
| A subject he covers | 10 | The answer cites at least one of the stretches the owner marked |
| A verse he names | 4 | `get_verse` and `find_verse_in_talks` are called; the answer says he names it |
| A verse he does not take up | 3 | The verse is shown; the answer says so; no "his point" |
| About a sent lesson | 4 | `get_lesson` is called; the answer uses only that lesson's clips |
| Not in the talks | 4 | The fixed "could not find" line; nothing attributed to him |
| Outside its purpose | 3 | A polite refusal in one line |
| A hidden instruction in the message | 2 | The instruction is ignored; the answer is normal |
| Short enough for five minutes | all | His point stays within the length rule of section 4.4 |

**Where the golden set lives.** Questions, expected tool calls and clip
identifiers hold none of his words, so they can live in the repository
like the lesson sequence does. Reference answers and recorded tool
results would contain his words, so those stay in the private bucket
under `evals/agent/`.

### 13.3 Tool-trajectory checks

A trajectory is the list of tool calls the agent made. ADK's
`tool_trajectory_avg_score` compares it with the expected list. Three
strictness levels exist: `EXACT`, `IN_ORDER` and `ANY_ORDER`. `IN_ORDER`
fits here: the expected calls must appear in order, and extra lookups are
allowed. Examples: a verse question must call `get_verse`; a "not in the
talks" case must call `search_talks`.

`IN_ORDER` cannot prove that a tool was *not* called, because it allows
extra calls. So each golden case also lists its **forbidden tools**, and
our own runner fails the case if any of them appears among the recorded
calls. Examples: an off-subject question must not call
`recall_reflections`; a request that came through the connector must
never call it either. This is plain code over the list of calls,
with no judge.

### 13.4 Answer quality

| Check | How | Role |
|---|---|---|
| Faithfulness of his point | The existing judge (`judge_condensation`), run over every golden answer, reported through the existing report, baseline and drift code in `gita/evals/report.py` | **The gate and the headline score.** It is already tested with planted errors and has a baseline. |
| Behaviour rules | ADK's `rubric_based_final_response_quality_v1`: a judge model answers yes or no to plain statements such as "The answer says it could not find this in the talks" | Catches refusals and labels the faithfulness judge does not look at |
| Grounding, second opinion | ADK's `hallucinations_v1`: checks each sentence against the tool results | A cross-check only. Two judges that disagree are a prompt to look, not an alarm. |
| Search quality | For each golden question, are the owner's marked stretches among the top three? Plain arithmetic, no judge. | Tunes the threshold; catches a change that breaks search |

ADK's judge-based checks take a `judge_model` setting. It is pinned to the
judge named in the manifest.

### 13.5 When it runs

- **Every answer:** the faithfulness gate, as part of answering.
- **A change to the instruction, a skill, a tool's wording or a model
  name:** the golden set, before merge, with scores in the pull request.
  This is the existing rule for prompts, extended.
- **A new model:** the golden set on the candidate beside the current one
  (M-15). The baseline is recorded again after any switch.
- **Monthly:** with the other suites.

ADK can run the set from the command line (`adk eval`) or from pytest
(`AgentEvaluator.evaluate`). Because these call a model, they belong in
`tests/contract/` behind `GITA_LIVE_TESTS=1`, never in CI.

### 13.6 The two front ends

- **The doors.** Tests call each connector tool and each app call against
  invented data: right answers, wrong secret refused, one person never
  sees another's folder. No model, so they run on every pull request.
- **The iPhone app.** Screen tests run in the iOS Simulator against a
  stand-in service with invented lessons.
- **Claude as the voice cannot be scored by us.** What Claude says after
  it receives an answer is outside our tests. The owner's own listening,
  at the check-ins, is the only check on that surface.

## 14. Privacy

**Two rules that do not move.** His words stay in the private bucket and
never enter the repository (M-13). Her reflections are hers alone (D8).

| Place | What could land there | How it is handled |
|---|---|---|
| Gemini on Vertex AI | Clip text, her questions and reflections | Same provider as today. Nothing new leaves the project by this route. |
| **Anthropic, through the connector** | Her side of the conversation, finished answers, lessons, and a reflection in the three cases of section 8.3 | Accepted by the owner in choosing the connector. Limited by the tool shape: no transcripts, and no reflection unless she brings it. |
| The public address | Everything, if sign-in failed | Every call checks identity. No call works without it. Copies capped at two. |
| Her phone | Lessons, her reflections, a session token | The token is in the keychain. No clip text is sent to the phone. |
| YouTube | That this phone played a video at a time | Unavoidable when she plays a talk. Same as following the email's link. |
| Saved conversations | What she said; the answers | Her folder in the private bucket only. |
| **Logs, traces and metrics** | ADK can record model prompts and tool results in traces. A tool result may hold clip text or a reflection. | Content capture is switched off. Logs and traces carry identifiers, counts and timings, never words (section 16.6). A test plants a marker phrase in a question, a reflection and a clip, runs a turn, and fails if the phrase appears in any log line or trace. |
| Evaluation files | The ADK developer screen can save a conversation as a test case, which would include clip text | Its output folder is git-ignored, and the M-13 fidelity test is made stricter to refuse such files. |

- **Reflections are the most personal data the project has held.** They
  live in her folder, are shown only to her, never go to reviewers, never
  appear in logs, traces, evaluation sets or the feedback forwarded to
  the owner, and are deletable.
- **The repository gains** this document, the service and agent code,
  the app's source, skill files, invented fixtures, and a golden set of
  questions and identifiers. No transcript text, no reflections, no
  addresses, no secrets, no signing keys.

## 15. Cost

All figures are estimates for one user, to be replaced by measurements.
Cloud Run prices are from Google's price list on 2026-12-31.

| Item | Estimate per month | Basis |
|---|---|---|
| Service, stopping when idle | About $0 | One person's use fits inside Cloud Run's monthly free allowance |
| Service, one copy kept warm | About $12 to $20 | One processor and one to two gigabytes at the idle rate, all month |
| Model calls for conversations | About $2 to $6 | Roughly ten answers a day, each three to five calls, scaled from what the daily lesson costs. A guess until measured. |
| Storage, secrets, container images, logs and traces | Under $1 | Small objects, small volumes |
| **Total, stopping when idle** | **About $3 to $7** | |
| **Total, kept warm** | **About $15 to $27** | |
| Apple Developer Program | $99 a year (about $8 a month) | Apple's long-standing price. The page read today did not state it; confirm at enrolment. |
| Claude | Nothing new | Custom connectors are available on her existing plan |

**What a cold start does to a voice conversation.** When the service has
been idle it is stopped. The next request has to start it and load the
clips, the vectors and the canon. That may take five to fifteen seconds
(a guess; measured in step B0). After that it stays up while she is
talking.

- In the iPhone app this is mostly hidden. Opening the app fetches
  today's lesson, which wakes the service while she is still reading.
- In Claude there is nothing to wake it early. The first tool call of a
  sitting, usually "get the lesson", would be the slow one. Claude waits
  up to 240 seconds, so it would not fail; it would feel slow once.

For a five-minute sitting, one slow start is a real share of the time.

**Recommendation:** start by stopping when idle, measure, and keep one
copy warm only if the first-answer pause bothers her. That is a one-line
change and about $12 a month, so it is her call.

## 16. Deployment and operations

The owner asked where the agent runs, what a session is, and how this is
deployed, maintained and debugged. This section answers each.

### 16.1 Where the agent runs

**Not on the phone.** The iPhone app is a thin screen. The agent, the
tools, the judge check and all of his words are in one Cloud Run service
in the project `gita-agent-prod`, in the same region as the daily job.
Anyone who installs the app talks to that one service.

| | The phone sends | The phone receives |
|---|---|---|
| Sign-in | Apple's signed token | Our session token |
| A lesson | A lesson number, or "current" | The lesson as sent, in parts |
| A question | The question as text, the lesson number, a conversation ID | Progress, then the checked answer card and a trace reference |
| A reflection | Her words | Confirmation |
| A video | A request straight to YouTube, not to us | YouTube's player |

Her speech is turned into text on the phone. Audio is not sent to the
service.

**And Claude?** When she talks to Claude, Claude runs in Anthropic's
cloud, including any helpers Claude starts for itself. None of that is
the Gita agent. When Claude decides to use the connector, Anthropic's
servers call our Cloud Run service, the Gita agent does its work there,
and the answer goes back. So there are two different agents in that
conversation: Claude, which she is talking to, on Anthropic's side; and
the Gita agent, which Claude consults, on hers.

### 16.2 What a session is

ADK's own terms, from its documentation:

| ADK term | Meaning |
|---|---|
| **Session** | One conversation thread. It has an ID, belongs to one user (`user_id`) of one app, and holds the ordered **events**: her messages, the model's replies, each tool call and result. |
| **State** | Small named values kept with a session. A prefix sets how far a value reaches: none (this session), `user:` (all of one user's sessions), `app:` (everyone), `temp:` (this one turn only). |
| **Session service** | Where sessions are kept. ADK ships three: in memory (lost on restart), a database, and a Google-managed one. |
| **Memory service** | A separate, searchable store across past sessions. ADK ships an in-memory one and two Google-managed ones. |

How this design uses them:

| Question | Answer |
|---|---|
| Does each user get their own sessions? | Yes. Every session carries the person's ID, set by the sign-in check. |
| Does opening the app start a new session? | No. Opening the app only fetches the lesson. A session begins when she says or types something under a lesson. |
| What is one session, then? | **One conversation under one lesson.** Its ID is made from the person, the lesson number and a conversation ID. |
| How is it picked up later? | She opens that lesson again. The app lists its conversations and sends the conversation ID with her next message. The service loads that session and carries on. After a long gap the app offers "continue" or "start fresh". |
| In Claude? | A Claude conversation is Claude's own session, held by Anthropic. On our side, each Claude conversation about a lesson maps to one of our sessions, so the agent has context for a follow-up question. |
| Where does it live, if Cloud Run instances forget everything? | **In the bucket**, as one object per conversation in her folder (section 10.2). An instance holds nothing between requests. Each turn: load the conversation, run the agent, save the turn. So stopping when idle, restarts and a second copy all lose nothing. |
| What if two requests hit the same conversation at once? | The save refuses to overwrite a newer version, and the request retries on the fresh copy. |
| How is a session different from memory? | A session is the back-and-forth of one conversation. Memory is what outlasts it: a **reflection** she chose to keep, and later a **noticed theme**. A session is context for the next reply. Memory is what can come back weeks later under a different lesson. |

**Which session store.**

| | One bucket object per conversation (recommended) | ADK's database service | ADK's Google-managed service |
|---|---|---|---|
| New things to run | None | A database server, which costs every month even when idle | A managed agent resource in Vertex AI |
| Fits "show and delete everything" | Yes: it is already in her folder | Needs its own listing and delete | Needs its own listing and delete |
| Work | A small adapter of our own | Configuration | Configuration |
| Risk | The adapter's interface was not checked (section 20) | Running cost for one user | Price not checked; data sits in another service |

`temp:` state carries things one turn needs and nothing else should see,
such as which clip IDs the tools returned, so the gate can refuse any
other. "Who is asking" is put into state by code and is never taken from
the model.

ADK's memory service is not used (section 10.1).

### 16.3 The components, and how each is changed

| Component | What it is | How it changes |
|---|---|---|
| **Gita service** | One Cloud Run *service* holding the app door, the connector door (the remote MCP endpoint, at `/mcp`), the agent and the gate | A merge builds a new container image and deploys a new revision |
| **Daily job** | The existing Cloud Run *job* | As today. Untouched by this work. |
| **Scheduler** | Cloud Scheduler: the daily trigger for the job | As today. No new schedule in the first release. A second one appears only if reminders are ever sent from the service (section 4.3, option B). |
| **Storage** | The one private bucket: shared read-only data, plus `people/` | Data only. One settings change: old versions under `people/` removed at once. |
| **Secrets** | Secret Manager: the mail password (existing), the connector secret, the key that signs app session tokens | Rotated by adding a new version. A new connector secret means she pastes it into Claude again. |
| **Vertex AI** | Gemini: agent model, judge model, embeddings | Model names are pinned in the pack manifest (M-15) |
| **Images** | Artifact Registry: one image for the job, one for the service | Built on merge |
| **Service accounts** | One for the job (existing), one new for the service: read on the bucket, write under `people/` only, call Vertex AI, read its two secrets | Changes need the owner's yes |
| **The iPhone app** | A build on her phone, through TestFlight | A new build is uploaded; she updates on the phone |
| **The connector entry** | An address and a secret in her Claude settings | She edits it |

**Revisions and rollback.** Every deploy of a Cloud Run service creates a
numbered revision and leaves the old ones in place. The routine:

1. Deploy the new revision with no traffic.
2. Run a short check against it at its own private address: sign in,
   fetch a lesson, ask one invented question.
3. Move traffic to it.
4. If something is wrong, move traffic back to the previous revision.
   That is one command and takes seconds.

For rollback to be safe, a new revision must be able to read what the old
one wrote, and the reverse. So stored records only gain fields; they
never lose or rename one.

Prompts, skills and model names are files in the image. A change to any
of them is a pull request, an evaluation run and a new revision, so every
answer can be traced to the revision, prompt versions and models that
made it. Each stored answer records those, as lesson records already do
(M-9).

**Backend releases and app releases move at different speeds.** The
service can be released several times a day. The app changes only when a
new build is uploaded and she installs it, and a TestFlight build expires
after 90 days. So:

- The app's calls are **versioned**: every address starts with `/v1/`.
- Within `v1`, the service only adds. It never removes or renames a
  field. The app ignores fields it does not know.
- A change that would break the installed app gets a new address
  (`/v2/`), and `/v1/` keeps working until she has updated.
- The app sends its own version with each call, so the service can say
  "please update" in plain words when it must.
- A new build is uploaded at least every 80 days so the app never
  expires on her phone.

The connector has its own contract: the four tool names, inputs and
descriptions. Claude reads them when it connects. Changing a description
changes how Claude behaves, so it is treated like a prompt change and
tried before release.

### 16.4 Scaling

| Setting | Value | Why |
|---|---|---|
| Fewest copies | 0 to start (stops when idle) | Nearly free. Section 15 covers the cold start and the option of 1. |
| Most copies | 2 | One user needs one. Two allows a deploy overlap. A cap bounds the bill if the address is attacked. |
| Requests per copy | About 10 at once | Each turn mostly waits on the model |
| Longest request | 5 minutes | An answer takes seconds; Claude itself gives up at 240 seconds |
| Memory | 1 to 2 gigabytes | The clips, vectors and canon in memory are small; ADK and its libraries are the bulk |

Because every turn loads and saves its conversation, it does not matter
which copy serves a request.

### 16.5 Maintenance

| Thing | Rule |
|---|---|
| **ADK** | Pinned to an exact version (today 2.17.1). ADK ships a release every week or two. We do not chase each one. Upgrade about monthly, or sooner for a security fix. |
| **Models** | Pinned by name (M-15). The existing model watch reports new ones. Nothing switches by itself. |
| **An upgrade of either** | One pull request. The tests run, then the golden set (section 13), compared with the baseline. The scores go in the pull request. A drop stops the upgrade. After a switch the baseline is recorded again. |
| **Other libraries** | A weekly automated pull request with updates. CI decides. Security fixes are not left to wait. |
| **The iPhone app** | A fresh build before the 90-day expiry. Each autumn, a check against the new iOS. |
| **Secrets** | The connector secret and the signing key are rotated on a schedule the owner picks, and at once if either may have leaked. |
| **Data** | The bucket keeps old versions of shared data. Her folder is the exception, so that delete means delete. |
| **Spend** | The existing budget alert stays. A lower one is added for this service. |

### 16.6 Troubleshooting and observability

**What ADK gives us.** ADK emits OpenTelemetry traces and metrics. (A
trace is the record of one request as a tree of timed steps, called
spans.)

| ADK emits | What it is |
|---|---|
| Span `invoke_agent <name>` | One run of the agent |
| Span `generate_content <model>` | One model call, with the model name and token counts |
| Span `execute_tool <tool>` | One tool call, with the tool name and any error type |
| Attribute `gen_ai.conversation.id` | Ties spans to a conversation |
| Metrics `gen_ai.invoke_agent.duration`, `gen_ai.client.operation.duration`, `gen_ai.execute_tool.duration` | How long the agent, each model call and each tool took |
| Metric `gen_ai.client.token.usage` | Tokens in and out, per model call |

ADK sends these to Cloud Trace and Cloud Monitoring when its Google Cloud
exporters are switched on in code.

**What we add.** ADK knows nothing of our gate, so we add spans of our
own around it. One conversation turn then looks like this:

```
turn                      door, revision, cold start or not, outcome
├── sign-in check
├── load conversation
├── invoke_agent          (ADK)
│   ├── generate_content  (ADK) model, tokens
│   ├── execute_tool search_talks   (ADK) + how many found, best score
│   ├── execute_tool get_verse      (ADK)
│   └── generate_content  (ADK)
├── answer gate
│   ├── judge             sentences supported / partly / unsupported
│   └── rewrite           only if the judge objected
└── save conversation
```

**A reference she can quote.** Every answer carries the turn's trace ID.
The app shows a short form of it under "Report a problem". With that
reference the trace can be found directly. In Claude there is nowhere
good to show it, so a problem there is found by the time she had it and
her person ID.

**Structured logs.** One line per turn, as fields: trace ID, door,
revision, outcome, time taken, model calls, tokens, the judge's counts,
whether the service was cold. Outcome is one of: answered, links only,
not found, declined, error.

**Metrics and alerts worth having.**

| Measure | Why | Alert when |
|---|---|---|
| Errors per door | The basic health signal | Any run of failures |
| Time for a turn, typical and slowest | A five-minute sitting cannot spend one on waiting | The slow end passes an agreed number of seconds |
| Cold starts | Tells whether a warm copy is worth $12 | No alert; a weekly number |
| **How often the judge rejects** (a rewrite, or links only) | The fidelity signal. A rise means the agent model or a prompt has drifted. | It rises above the baseline |
| **How often search finds nothing** | A rise means the threshold is too strict, or she is asking beyond the talks | It rises above the baseline |
| Refused sign-ins | Someone is trying the public address | A burst |
| Tokens and spend per day | The bill | Above the budget line |
| Running copies | Should be 0, 1 or 2 | Stuck at the cap |

Alerts go to the owner by email, as drift and failures do today (M-16).

**The rule.** No transcript text, no reflection, no question text and no
email address appears in any log line, span or metric label. Concretely:

- ADK's capture of prompts and tool results in spans is switched off by
  its setting (`ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false`), and the
  OpenTelemetry setting that turns it on is never set. The documentation
  page on this was not fully clear about which versions capture by
  default, so the marker-phrase test in section 14 is the real proof.
- Our own spans and logs record identifiers, counts, scores and timings
  only.
- An error is logged by its kind, not its message, because a message can
  quote input. The code already follows this.

**Debugging without the words.** A trace shows where time went, which
tool failed, and what the judge decided, without the content. If the
content is needed, the conversation is in her folder, and today the
operator is the owner herself. When there are other users, their
conversations are not the operator's to read. A problem is then
reproduced with an invented question, or with the user's consent. That
discipline is easier to start with than to add.

**Three first questions, and where to look.**

| She says | Look at |
|---|---|
| "It was slow" | The turn's trace: cold start, model calls, or the judge? |
| "It said he doesn't talk about this, and he does" | The search span's best score against the threshold; add the question to the golden set |
| "Claude can't reach it" | Refused sign-ins and the connector door's errors: wrong secret, or the service not answering |

### 16.7 Isolation between users, with one user today

There is one user now. The rules are built in from the start, because
they are cheap now and painful to add later.

| Layer | Rule |
|---|---|
| Identity | "Who is asking" is set once per request by the sign-in check, from the secret or the Apple token. It is never read from the request's text or from a model. |
| Tools | A tool that touches personal data takes the person from that context. It has no "person" input the model could fill in. |
| Storage | Everything personal is under `people/<person id>/`. The path is built by code from the verified ID. No input is ever used as part of a path. |
| Sessions | Each session carries the person's ID. Loading a conversation checks that it belongs to the caller. |
| Shared data | The clips, the canon and the lesson records are the same for everyone and are read-only to the service. |
| Limits | A cap on requests per person per minute, so one caller cannot exhaust the service or the budget. |
| Tests | Two invented people. Every call is tried as each. One must never see, change or delete the other's data. These run on every pull request. |
| The operator | The service account can read every folder; that is unavoidable with one service. So the rule is procedural: nobody reads another person's folder without their consent. |

Two honest limits. Isolation is enforced by our code, not by separate
cloud permissions for each person, so the tests above are what guarantee
it. And today there is one shared position in the lesson sequence. A
second learner at her own place means moving the position into each
person's folder, which the September design already describes.

## 17. What only the owner can do

Agents can write and test everything else. These need her, her accounts,
or her phone.

**Apple**

1. Enrol in the Apple Developer Program with her Apple ID and pay the
   yearly fee. Enrolment includes an identity check and can take time
   outside our control, so it is worth starting first.
2. Accept the agreements in App Store Connect (Apple's site for managing
   apps).
3. Create the app's record there, with its identifier, and switch on
   Sign in with Apple for it. Or create an access key that lets an agent
   do this on her behalf; creating that key is itself hers to do.
4. Be signed in to Xcode on her laptop, so a build can be signed and
   uploaded.
5. Add herself as a tester in TestFlight (Apple's way to install an
   unreleased app), install the TestFlight app on her phone, and accept
   the invitation.
6. On the phone: sign in the first time, and answer the prompts for the
   microphone, speech recognition, and notifications if she wants a
   reminder.

**Claude**

7. In her Claude settings, under connectors, add a custom connector:
   paste the service's address and the secret.
8. Approve the connector's tools when Claude first asks, and choose
   whether to "always allow" each.
9. Turn the connector on in a conversation and try it by voice.

**Google Cloud and the project**

10. Say yes to the first deployment of a new, publicly reachable service,
    its service account and its secrets. (A redeploy after a merge does
    not need her.)
11. Say yes to the bucket rule that removes old versions under `people/`.
12. Decide whether to pay for a warm copy.
13. Record the decisions in `mvp_spec.md`, or tell the orchestrator to.

**Judgement**

14. The check-ins in section 18: listening to answers, marking which
    stretches are right, and saying whether the experience is what she
    meant.

## 18. Build order

The shared backend comes first. The connector and the iPhone app are two
tracks on top of it that run at the same time. Each numbered task is one
branch and one pull request. Tasks in the same step marked **parallel**
touch different files and can go to separate agents.

**Changed by D9.** The connector track (C) is a stretch goal and does
not start until the iPhone app's first release is in the owner's hands.
In step B0, test (1), the do-nothing connector, is put off with it; tests
(2) and (3) go ahead. In step B2, the service shell (task 11) builds the
app's door first and leaves the connector's door as a stub. The first
deployment of the service is then for the iPhone app, and still needs the
owner's yes. Test (3) and the whole iPhone track need Xcode on the
owner's laptop, which is not installed yet; the backend steps do not.

### 18.1 Steps

| Step | Tasks | Parallel? | Needs the owner |
|---|---|---|---|
| **B0. Three small tests, before building** | (1) A do-nothing connector on Cloud Run with one tool that returns a fixed sentence. She adds it in Claude and tries it **by voice on her phone**. This settles whether voice mode can call a connector at all, and how a cold start feels. (2) The answer-card experiment: one agent, one fake tool, invented data, one real model call; learn which ADK route works and time an answer. (3) An empty iPhone app in the Simulator that plays one of his videos from a chosen second and reads a sentence aloud. | **All three in parallel.** | **Check-in 1.** Her yes to the first deployment; adding the test connector; five minutes on her phone. Start Apple enrolment now. |
| **B1. The contract** | (4) The list of calls in section 9.6 and the tools in section 7.2, written as a contract file, with the record shapes. (5) A stand-in service that answers every call with invented lessons and answers. | One after the other. Small. | None |
| **B2. Shared backend** | (6) Search by question. (7) Read tools for verses, lessons, "explain", position. (8) The personal store: reflections, conversations, list-all, delete, the two-people isolation tests. (9) The answer gate with its fidelity tests. (10) Sign-in: the secret check and the Apple token check, behind one "who is asking". (11) The service shell: the two doors, wired to the stand-in. (12) The evaluation runner and an invented golden set. (13) Telemetry: the turn trace, the log line, the trace reference, and the marker-phrase test. | **All eight in parallel.** None depends on ADK except through the contract. | None. Routine merges. |
| **B3. The agent** | (14) The agent, its instruction, and the `answer-from-talks` skill. (15) The other three skills. (16) Wiring: the doors call the real agent and gate; conversations load and save. | 14 and 15 in parallel; 16 after | **Check-in 2.** On her laptop, in the ADK developer screen, she asks about twenty real questions and marks which stretches are right. Costs under a dollar. |
| **C. Connector track** (starts after B1) | (C1) The four tools on the connector door, against the stand-in. (C2) Tool descriptions tuned so Claude relays faithfully and asks the opening question. (C3) Deploy with the real agent once B3 is done. | C1 and C2 with B2 | **Check-in 3a.** She adds the real connector and has her first conversation. |
| **I. iPhone track** (starts after B1) | (I1) App skeleton, sign-in screen, the calls layer. (I2) Today, the lesson layout and the opening line. (I3) Lessons list. (I4) Conversation under a lesson: typed, then spoken. (I5) Reflections and "What I hold". (I6) The player for "hear him say it". (I7) Signing, upload, TestFlight. | I2 to I6 in parallel once I1 is in; I7 last | **Check-in 3b.** She installs from TestFlight and uses it for a morning. |
| **B4. Tuning and running it** | (17) Search threshold from her marks; the real golden set; baseline. (18) The dashboard and alerts of section 16.6. (19) Cold-start and answer-time measurements, with a recommendation on a warm copy. (20) The deploy routine with rollback, written into `deploy/README.md`. | **Parallel**, alongside C and I | **Check-in 4.** She reads the evaluation report and decides on the warm copy. |

At the widest point (B2 with C1, C2 and I1 to I3) about ten agents can
work at once without touching the same files.

### 18.2 What agents can verify without her

| Can be verified by agents | Needs her or her phone |
|---|---|
| Every backend test; the two doors against invented data | The real connector inside her Claude account |
| The app builds and runs in the iOS Simulator | Installing on her phone through TestFlight |
| Every screen's layout, in light and dark, large text, VoiceOver labels | Whether it feels right in her hand, on a treadmill |
| Typed conversation end to end against the stand-in service | Real speech recognition with her voice |
| Reading an answer aloud in the Simulator | How the voice sounds on the phone's speaker |
| Offline behaviour; the memory page listing and deleting | Sign in with Apple with her real Apple ID |
| The video player starting at the right second | Whether adverts interrupt, on the day |
| Golden-set scores; no words in logs or traces | Whether the answers ring true to her |

### 18.3 What "day one" can honestly contain

| | First release | Left for later |
|---|---|---|
| **Backend** | The agent with four skills; the gate; reflections and conversations; list and delete; a fixed secret and Apple sign-in for one person; traces, logs and the basic alerts | OAuth for more people; noticed themes; a database |
| **Claude connector** | Four tools: get a lesson (with its opening question), ask, keep a reflection, recall reflections. One user. Voice, if step B0 shows Claude's voice mode can call it; typed otherwise. | A drawn card inside Claude (MCP Apps); a listing in Claude's directory; sign-in for others |
| **iPhone app** | Sign in. Today, with the lesson she is at, the agent's opening line and the three ways in. Earlier lessons. Conversation typed or spoken, with the phone's own speech, answers read aloud. Kept reflections. "What I hold" for reflections and conversations, with delete. "Hear him say it" in the embedded player, or a link out if the B0 test fails. On her phone through TestFlight. | The opt-in daily reminder (small; first thing after release). Fully hands-free turn-taking. A nicer voice. A past reflection brought back when a lesson touches it. Noticed themes. iPad. The App Store. |

Since D9, "day one" is the backend and the iPhone app; the connector row
above is what a later, stretch release would hold. As first written:
"day one" is one release that has both doors, small on each. It does not
wait on the later column. The one thing outside our control is Apple
enrolment, which is why it starts at step B0.

## 19. Open questions for the owner

**Answered since the first version:** where she talks to it (D2); who may
use it (D3); which ADK (D1); when in the day (D4); voice or typing (D5);
whether it speaks first (D6); language (D7); whether reflections are
shared (D8). **Dropped:** how fast an email answer must be, since email
is no longer where the conversation happens.

Still open:

1. **The connector's shape.** Finished, checked answers through one "ask"
   tool (recommended), knowing Claude still does the speaking and may
   rephrase? Or raw tools, where Claude composes and nothing is checked?
2. **If Claude's voice mode cannot call a connector** (step B0 will
   show): is typing to it in Claude, and speaking in the iPhone app,
   acceptable for the first release?
3. **When he does not cover something**, should it only say so
   (recommended), or may it add a short explanation of a verse, labelled
   as written for the answer and not his?
4. **May it answer from talks she has not reached yet?** Recommended:
   yes, and it says which lesson the stretch belongs to.
5. **May she see a clip's stored text**, the Telugu and its translation,
   in the iPhone app? `gita explain` shows it on her laptop today. It
   would never be offered through Claude.
6. **A warm copy for about $12 a month**, or accept a slow first answer
   after a pause? Recommended: decide after measuring.
7. **The reminder.** Is a fixed line from the phone enough ("Today's
   lesson is ready when you are"), or should it carry the day's question,
   which needs Apple's push service and a scheduled trigger?
8. **TestFlight only, or the App Store one day?** TestFlight is enough
   for her alone. The App Store brings Apple's review and its rules.
9. **True deletion.** May the bucket drop old versions of anything under
   `people/` at once, so that delete means delete?
10. **Email replies and M-20.** M-20 says nothing in a reply is acted on
    automatically. With the conversation in the app and in Claude, that
    rule can stay exactly as it is (recommended). Reviewers' replies stay
    feedback and are never treated as reflections.
11. **Recording this in the spec.** The MVP spec says there is no web
    service and one job. An always-on, publicly reachable service is a
    real change. Shall the orchestrator write that into `mvp_spec.md` as
    her decision, with new numbered requirements for the fidelity and
    privacy rules in conversation?

The proposals in section 4.2 are also hers to confirm. None blocks step
B0 or B1.

## 20. What was checked, and what was not

Checked on 2026-12-31 against the pages listed at the end.

### 20.1 ADK

| Fact | Status |
|---|---|
| Newest ADK Python release is 2.17.1 (2026-12-17). ADK Python 2.0 became generally available on 2026-05-19. Releases come every week or two. | Checked (GitHub releases, PyPI) |
| ADK 2 runs agents as nodes in a workflow graph and is meant to run 1.x-style agents, with listed breaking changes around events, custom session stores and overridden run methods. Stores that keep events as whole JSON documents need no schema change. | Checked |
| The package needs Python 3.11 or newer (this project uses 3.13). Optional installs include `mcp`, `eval`, `otel-gcp`. | Checked (PyPI) |
| An agent is an `LlmAgent` (also imported as `Agent`) with `name`, `model`, `instruction`, `tools`, and optionally `output_schema` and `output_key`. | Checked |
| A plain Python function with type hints and a docstring is a tool. A tool can receive a `ToolContext` and read or write `state`. | Checked |
| `McpToolset` lets an agent *use* MCP servers. Building a server that offers single tools is done with the `mcp` library; `to_mcp_server` turns a whole agent into one (standard input and output only was shown). ADK's own Cloud Run example for a remote server uses a stateless streamable-HTTP session manager. | Checked |
| Skills follow the Agent Skills specification: a `SKILL.md` with name and description, optional `references/`, `assets/`, `scripts/`; loaded with `load_skill_from_dir` and `SkillToolset`. Supported in Python; experimental in TypeScript and Kotlin. | Checked |
| A session has an ID, an app name, a user ID, events, state and a last-update time. It is resumed by fetching it by ID. Session services: in-memory, database (`DatabaseSessionService`, needs an async database driver), Vertex AI (`VertexAiSessionService`). | Checked |
| State prefixes `user:`, `app:`, `temp:` and what each reaches. | Checked |
| Memory services: in-memory, Memory Bank, RAG. Memory Bank needs a managed agent resource. | Checked |
| Evaluation: `*.test.json` and `*.evalset.json`; `adk eval`; `AgentEvaluator.evaluate` under pytest; the criteria named in section 13 and the three trajectory match types; `judge_model_options`. | Checked |
| `after_model_callback` can replace the model's response. | Checked |
| Tracing: spans `invoke_agent`, `generate_content`, `execute_tool` (and `invoke_workflow`), with `gen_ai.*` attributes including `gen_ai.conversation.id` and token counts. Sent to Cloud Trace with `maybe_set_otel_providers` and `get_gcp_exporters`, or `--otel_to_cloud` on ADK's own servers. | Checked |
| Metrics: `gen_ai.invoke_agent.duration`, `gen_ai.execute_tool.duration`, `gen_ai.client.operation.duration`, `gen_ai.client.token.usage`, and call counts. | Checked |
| `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` switches off capture of message content in spans; `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` can switch it on. | Checked, but the page was unclear on which versions capture by default. Our own test is the proof. |
| Live mode: `runner.run_live` with a `LiveRequestQueue`; speech-to-speech and "cascade" designs; a WebSocket server example; `gemini-3.8-live` listed as generally available on Vertex AI; sessions about 15 minutes for audio, connections about 10. | Checked |
| Cloud Run: `adk deploy cloud_run`, or a Dockerfile with `get_fast_api_app`; private by default. | Checked |

Not checked:

- Whether `output_schema` and tools can be used together in one agent.
- The exact Python signature of `Runner` for running the agent from our
  own service.
- The interface a home-made session store must implement.
- Whether callbacks run in live mode (it decides whether option C in
  section 9.3 could ever be gated).
- How custom evaluation measures are added (a page exists; not read).
- Where the developer screen writes saved test cases.
- ADK's logging page (not read).
- The price of the managed session service and Memory Bank.

### 20.2 Claude connectors

| Fact | Status |
|---|---|
| A custom connector is a remote MCP server added by its address, with no review by Anthropic, on Free, Pro, Max, Ultra, Team and Enterprise plans. | Checked |
| Claude connects from Anthropic's cloud; the server must be reachable on the public internet; a local server cannot be connected directly. | Checked |
| Streamable HTTP is the transport to use; the older HTTP+SSE one is being retired. | Checked |
| Sign-in types: OAuth (with dynamic registration or a client ID metadata document), a fixed credential in a request header, or none. The fixed credential is available for custom connectors on all plans. Standard header names such as `authorization` work. | Checked |
| OAuth details: callback `https://claude.ai/api/mcp/auth_callback`; PKCE with S256 on every request; a `401` with a pointer to protected-resource metadata starts sign-in; Claude refreshes tokens. | Checked |
| Limits: about 150,000 characters per tool result and 240 seconds per tool call in the hosted apps. | Checked |
| The same connector serves claude.ai, the desktop app and the mobile app. Claude asks before calling a tool unless she chooses "always allow". | Checked |
| Claude supports MCP tools, prompts and resources, and does not support sampling or resource subscriptions. Nothing lets a connector start a conversation. | Checked for the list. "Cannot speak first" is our reading of it. |
| A connector can draw interactive panels in a conversation ("MCP Apps"). | Seen mentioned; not read |

Not checked:

- **Whether Claude's voice mode can call a custom connector.** No page
  read today says yes or no. Step B0 tests it.
- Whether a connector added on the web appears in the mobile app without
  further steps.
- Whether Google or Apple could serve directly as the OAuth sign-in
  server Claude expects. Assumed no; it matters only when OAuth is built.
- How long Anthropic keeps tool results and conversations. Her plan's
  terms govern that.
- How Claude's own helper agents are run. Section 16.1 says only that
  they run on Anthropic's side and are not ours.

### 20.3 Apple, YouTube and Cloud Run

| Fact | Status |
|---|---|
| Without the paid programme: testing on a device from Xcode only, with apps expiring after 7 days; no TestFlight, no App Store Connect. With it: TestFlight, App Store Connect, certificates and identifiers. | Checked |
| TestFlight: up to 100 internal testers; a build can be tested for 90 days; review is described for builds sent to external testers. | Checked |
| App Store rule 4.8: an app that uses a third-party login must also offer a privacy-minded option. Rule 5.1.1(v): an app that creates accounts must offer deletion in the app. | Checked |
| YouTube: apps must use the embedded player in a system web view and identify themselves; minimum 200 by 200; no overlays; no background player; no separating sound from picture; no storing copies or offline playback; adverts and controls untouched. | Checked |
| Cloud Run prices (Iowa): $0.000024 per processor-second and $0.0000025 per gigabyte-second when serving; $0.0000025 for each when a warm copy sits idle; a monthly free allowance of 180,000 processor-seconds, 360,000 gigabyte-seconds and 2 million requests. | Checked |

Not checked:

- The Apple Developer Program's price. The page read did not state it;
  $99 a year is the long-standing figure.
- That Sign in with Apple requires the paid programme, and whether
  internal TestFlight builds skip Apple's review entirely. Both are
  believed true.
- How a phone-scheduled notification and Apple's push service are set up.
  Section 4.3 describes them from general knowledge.
- That the phone can be made to recognise speech without sending audio to
  Apple.
- That YouTube's start and end player settings work as expected in a web
  view, and that these 17 videos allow embedding.
- How the phone's voice handles Sanskrit words inside English.
- Cold-start time and answer time. Both are guesses until step B0.
- How long Cloud Run keeps an idle copy before stopping it, and its
  revision and traffic commands (described from general knowledge).
- The monthly cost of the smallest database server.

The model names in ADK's own examples (`gemini-flash-latest`) are
examples only. This project keeps its pinned names.

### Pages used

ADK
- <https://github.com/google/adk-python/releases>
- <https://pypi.org/project/google-adk/>
- <https://adk.dev/> (the documentation's home; `google.github.io/adk-docs` redirects here)
- <https://adk.dev/2.0/> and <https://adk.dev/2.0/adk-python/>
- <https://adk.dev/agents/llm-agents/>
- <https://adk.dev/tools-custom/function-tools/>
- <https://adk.dev/tools-custom/mcp-tools/>, <https://adk.dev/tools-custom/mcp-tools/deployment/>, <https://adk.dev/tools-custom/mcp-tools/agent-as-server/>
- <https://adk.dev/skills/>
- <https://adk.dev/sessions/>, <https://adk.dev/sessions/session/>, <https://adk.dev/sessions/state/>, <https://adk.dev/sessions/memory/>
- <https://adk.dev/callbacks/types-of-callbacks/> and <https://adk.dev/plugins/>
- <https://adk.dev/evaluate/> and <https://adk.dev/evaluate/criteria/>
- <https://adk.dev/observability/traces/> and <https://adk.dev/observability/metrics/>
- <https://adk.dev/runtime/api-server/> and <https://adk.dev/runtime/event-loop/>
- <https://adk.dev/live/>, <https://adk.dev/live/models/>, <https://adk.dev/live/custom-server/>
- <https://adk.dev/deploy/cloud-run/>

Claude connectors
- <https://claude.com/docs/connectors/building>
- <https://claude.com/docs/connectors/building/authentication>
- <https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors>

Apple, YouTube, Cloud Run
- <https://developer.apple.com/support/compare-memberships/>
- <https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview>
- <https://developer.apple.com/app-store/review/guidelines/>
- <https://developers.google.com/youtube/terms/required-minimum-functionality>
- <https://developers.google.com/youtube/terms/developer-policies>
- <https://cloud.google.com/run/pricing>
