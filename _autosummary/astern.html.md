# astern

astern — look astern: mine your past Claude Code sessions.

The crow’s nest (`crowsnest`) watches the sessions that are running now; astern
looks back at the wake they left. It reads the transcripts Claude Code already writes,
keeps its own store of turns and findings, and answers, without spending tokens twice:
what problems recur, where agents get stuck, what one-off code keeps being rewritten,
what words you and your agents do not share.

Core contract: [`astern.tools`](astern.tools.html.md#module-astern.tools) (plain functions, JSON in, JSON out) over
[`astern.sources`](astern.sources.html.md#module-astern.sources) → [`astern.turns`](astern.turns.html.md#module-astern.turns) → [`astern.store`](astern.store.html.md#module-astern.store) with
[`astern.ledger`](astern.ledger.html.md#module-astern.ledger) deciding what still needs analyzing, [`astern.lenses`](astern.lenses.html.md#astern.lenses)
answering the questions, [`astern.provenance`](astern.provenance.html.md#module-astern.provenance) tracing a line of code back to the
turn that wrote it, and [`astern.judge`](astern.judge.html.md#module-astern.judge) the one LLM seam.

### Modules

| [`chatgpt`](astern.chatgpt.html.md#module-astern.chatgpt)               | ChatGPT chats as a searchable home, from the official data export.                          |
|----------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| [`claude_ai`](astern.claude_ai.html.md#module-astern.claude_ai)           | claude.ai chats as a searchable home, from the official data export.                        |
| [`context`](astern.context.html.md#module-astern.context)               | How large a live session has become: the tokens its last request carried.                   |
| [`conversations`](astern.conversations.html.md#module-astern.conversations)   | The chats of an assistant's data export as plain records, without the Claude Code shape.    |
| [`corrections`](astern.corrections.html.md#module-astern.corrections)       | Corrections the user had to repeat: themes corrected in two or more sessions.               |
| [`editor_history`](astern.editor_history.html.md#module-astern.editor_history) | When did a text first appear in a file, according to the editor's own history?              |
| [`effect`](astern.effect.html.md#module-astern.effect)                 | `effect`: after a fix, re-run the candidate's detector and say whether the pattern fell.    |
| [`entire`](astern.entire.html.md#module-astern.entire)                 | Enable and inspect the [Entire CLI](https://github.com/entireio/cli) safely, per repo.      |
| [`estimate`](astern.estimate.html.md#module-astern.estimate)             | What will judging this batch cost? — features, a fitted model, a prediction.                |
| [`facts`](astern.facts.html.md#module-astern.facts)                   | A metadata-only index over every transcript: what was called, by which model, who wrote.    |
| [`gemini`](astern.gemini.html.md#module-astern.gemini)                 | Gemini chats as a searchable home, from Google Takeout.                                     |
| [`grep`](astern.grep.html.md#module-astern.grep)                     | Regex search over raw transcripts, across every home, with no index to maintain.            |
| [`importers`](astern.importers.html.md#module-astern.importers)           | The chat importers: one registry, so a new assistant's export is one entry.                 |
| [`improve`](astern.improve.html.md#module-astern.improve)               | `improve`: one pass of the improvement loop, after a refresh.                               |
| [`instructions`](astern.instructions.html.md#module-astern.instructions)     | Which agent instructions were in force at a date?                                           |
| [`items`](astern.items.html.md#module-astern.items)                   | What one item of work (an issue, a pull request) cost in agent work.                        |
| [`judge`](astern.judge.html.md#module-astern.judge)                   | The `judge=` seam: an LLM call that returns text or JSON *and says what it cost*.           |
| [`ledger`](astern.ledger.html.md#module-astern.ledger)                 | Idempotency: what has already been analyzed, so no token is spent twice.                    |
| [`lenses`](astern.lenses.html.md#astern.lenses)()                      | The registered lenses: name, kind (H = heuristic, L = LLM-judged), version, one line.       |
| [`packages`](astern.packages.html.md#module-astern.packages)             | The package universe: which repositories exist, what they ship, and how a path maps to one. |
| [`propose`](astern.propose.html.md#module-astern.propose)               | `propose`: triage new `recurring` candidates and file them where they belong.               |
| [`provenance`](astern.provenance.html.md#module-astern.provenance)         | From a line of code back to the session turn that wrote it.                                 |
| [`recall`](astern.recall.html.md#module-astern.recall)                 | Recall: what did past sessions already think, try and decide about X?                       |
| [`recurring`](astern.recurring.html.md#module-astern.recurring)           | `recurring`: what keeps happening across sessions, as scored, stable candidates.            |
| [`refresh`](astern.refresh.html.md#module-astern.refresh)               | Keep astern's store and recall index fresh, and say so when they are not.                   |
| [`report`](astern.report.html.md#module-astern.report)                 | Cross-session reports: one aggregator + markdown renderer per lens.                         |
| [`skills`](astern.skills.html.md#module-astern.skills)                 | The skills astern ships, and the command that makes an agent host see them.                 |
| [`sources`](astern.sources.html.md#module-astern.sources)               | Where the transcripts are: homes, session files, raw records.                               |
| [`spend`](astern.spend.html.md#module-astern.spend)                   | Spend thresholds: a warning level and a hard level per session or per project.              |
| [`store`](astern.store.html.md#module-astern.store)                   | Where records, findings and the ledger live: one directory, several JSON stores.            |
| [`text_history`](astern.text_history.html.md#module-astern.text_history)     | Which commits brought a text into a repository, and which took it out?                      |
| [`timeledger`](astern.timeledger.html.md#module-astern.timeledger)         | Time ledger: where the owner's time and the agents' time went, per bucket, over a window.   |
| [`tools`](astern.tools.html.md#module-astern.tools)                   | The SSOT of what astern does: plain functions, JSON-able in, JSON-able dict out.            |
| [`topics`](astern.topics.html.md#module-astern.topics)                 | Living topic pages: sessions grouped by topic, one short page each, kept current.           |
| [`turns`](astern.turns.html.md#module-astern.turns)                   | From raw transcript records to one record per user→assistant turn, plus session meta.       |
| [`views`](astern.views.html.md#module-astern.views)                   | The compressed markdown a judge reads instead of a transcript.                              |
