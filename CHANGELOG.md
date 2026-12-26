# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- `astern install-skills` places its skills with `skill.install_bundled`, the installer the other packages use. A second run where symbolic links do not work now reads `ok` (an identical copy), no longer `conflict`, and leaves that copy as it is with `--force` too. A copy placed from this version on holds a small `.skill-install.json`: it is replaced when the package's skill changed, unless somebody edited it. One from before needs `--force` then. A link whose target is gone, or that leads into a throwaway install such as `uvx`, is replaced without `--force`; run from such an install, the command places a copy. A `skills` folder that is a link into a package's own files is refused, and so is, with `--force`, one into a git checkout that has a skill of that name.
- An item's `repo` may also be the address of a web page on github.com, a Windows path, or end in `.GIT` (`astern items`); what cannot be a repository's name is an error that names the item, no longer an item that joins nothing, or every session. The docstring names the folders the join cannot tell apart (#168).
- `astern sync` skips a transcript it cannot read or parse and names it in `unreadable`, with the reason, instead of stopping there; what the store holds of it stays, also when the file cannot be opened. `astern refresh` ends with an error when it could read none of those written since the last sync; one bad file does so once and is only named after that (#150).
- `astern refresh` takes the subagent transcripts of a session quiet for 30 days (or for the spend window, if longer) out of the spend check's own store, which used to keep every one (#150).
- `astern propose` takes an issue for a candidate's own only when the candidate's marker starts a line outside a code block, so an issue that quotes one is not mistaken for it (#150).
- `astern why` says how many matching tool calls, at least, it left out because they were made more than a day after the commit's author date (an amended commit keeps its first date), instead of saying that no call contains the line (#167). On Windows a session's folder is found whatever its case.
- `astern grep` no longer takes long to start for a counted group with spaces in it, such as `(a b ){0,200}`: its `rg` prefilter repeats the group freely instead of compiling a copy for each time (#172).
- `astern chat-import --complete` follows a linked file one link at a time and judges each folder on the way, also for a link inside a folder it is given; before, only the first and the last place counted. `chats-20261101.json` and `claude-2026-11.json` are read as dated files, no longer as one part of several. A path typed in another case than the folder lists is the same file. A manifest that is a link stays one, and keeps its permissions (#165).
- `astern effect` reaches a verdict for a pattern whose hits lie further back than the time just before its fix: with no hit there, the baseline is the longer period the pattern was found in (`mined_since`, now noted on each candidate), up to the close (`baseline`, `baseline_since`, and a line in the comment). A baseline does not reach back before an earlier fix that worked. A pattern found after its fix and in no session before it is `recurred`, with "No baseline" in the comment, instead of `inconclusive`. A verdict stored before stays as it is. The two shares of `astern effect-report` are not comparable with those of 0.0.98 or earlier, and its output says so in `note` (#151).
- `astern effect` around a second close (#171): a candidate marked `filed` by hand is measured again once its issue closes anew; an issue closed as not planned gets no comment and no measurement, also when the verdict was not sent yet or the close date is the same; a candidate marked `closed` by hand on such an issue is measured, and nothing is sent; what could not be sent because the issue could not be read is listed in `errors` and sent by a later run; a `closed_at` that is no date is listed in `errors` and the run goes on.
- `astern chat-import --complete` stops before it retires anything when a conversations file was not read as a list of chats (#164): one beside a loose claude.ai file, one inside another ZIP, one still downloading, a ChatGPT part that is valid JSON but no list, or a subfolder that cannot be listed. A loose file is judged by the files beside it; when it is a link, also by those beside the file it leads to. The chats read before the stop stay written, and the next import knows them (in a home that has had an import before). An import without `--complete` is unchanged.
- An item of `astern items` may name its `repo` (`owner/name`): the branch and issue-number rules then join only sessions that ran in a folder of that name, so the same branch in another repository no longer adds to its cost. Without `repo` nothing changes.
- `astern why` on a blank line, or one past the end of the file, answers with a note and what `git blame` knows instead of a traceback. Without a trailer it also searches the sessions that were open near the commit and went on for more than a day after it, up to a day after the commit.
- `astern effect` measures a recurred candidate again once its issue is closed a second time; the first verdict moves to `past_effects`. An issue `gh` cannot comment on or reopen no longer ends the run: it is listed in `errors`, its verdict is stored, and the next run sends what is left, unless the candidate was marked otherwise since. `astern improve` still fails when that happens.
- `astern grep` finds the same sessions with and without `rg` when a space of the pattern stands for more in the transcript: a line break, several spaces, a stripped tag, the step from one text block to the next. With `--roles tool`, a pattern that names the brackets before a tool's input (`\[Bash\] git`) works too.
- The judge (`astern judge`, `propose`, `synopsis`) runs on the signed-in Claude plan whatever the shell exports: its `claude` is started without the API credentials, endpoints and provider switches the shell may export (`ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_USE_BEDROCK` and the like). To bill an API key on purpose, pass a `judge=` of your own.
- `astern propose` takes its `top_k` from the candidates seen in at least `min_sessions` sessions; it used to take the ten highest scores first and drop the rare ones after, so a run could judge fewer than ten, or none. A candidate whose issue exists already is now marked `filed` and linked to it, instead of staying `new` and taking a place in every run.
- `astern refresh` syncs the subagent and workflow transcripts written inside the spend window before it checks the spend thresholds, so what a session delegated in that window counts toward its thresholds and its project's, as documented. (An older transcript of a session still running counts once `astern sync --kinds session,subagent` has read it.) It does so only when a threshold is set, and reports the counts as `sync_nested`. They are kept in a store of the check's own (`<store>/nested/`), so no other verb lists, indexes or judges them. A turn that several transcripts of a session hold, as a forked subagent repeats its parent's, counts once.
- The spend check names in `unreadable` two more kinds of damaged store entry it used to skip without a word (#119): a level file the store cannot decode (it is then read as no level and rewritten), and a directory standing where a session, turns or level file should be.
- Damaged turn data no longer stops the spend check, so a scheduled `astern refresh` still reads the status (#115). A turn list that is not a list or not valid JSON, a turn that is not an object, and a parent id that is not a string are left out and named in `unreadable`. A usage or token count that is not a number, or a `models` field that is not a list, counts as zero or as `unknown`. A session or turns file that cannot be decoded or read is named in `unreadable` too, and a count above 10^15 tokens counts as zero. An `$ASTERN_SETTINGS` naming a missing file is now said in the result as `settings_missing`, which `astern refresh` shows, instead of being silently read as no thresholds.
- `estimate.fit`'s fallback prices small views right (#99). Its intercept is the smallest cost less what the anchor slope says the smallest view adds. The anchor slope is the data's own least-squares slope (raised to 1/6 token per char) when there are two view sizes or more, else the prior's 0.27. Before, it was the minimum over every noisy point, priced with the prior's slope. On 5 to 8 noisy calls, half at the view cap, 2k-char views were under-priced by 20 to 48% (median); now about 0%. View sizes within 1% of the size range lever as one size, so two far views a few chars apart no longer pass as two places.
- Spend thresholds, edge cases (#95). A check that cannot see the settings (no default file, or a default file with no `spend` section) no longer clears stored levels, so a scheduled `astern refresh` without `$ASTERN_SETTINGS` no longer re-arms every crossing. A file named on purpose, `"spend": null` or `"spend": {}` still switch thresholds off and clear them. **Changed:** `"spend": false`, `[]`, `0` or `""` used to read as "off" and is now refused; write `"spend": null` or `{}` to switch thresholds off. A stored level or session entry that is not an object, or a level entry that is not valid JSON, is reported in `unreadable` instead of failing the check (a level entry is rewritten). `token_keys` refuses an empty name; `spend.events(since=…)` refuses an unparseable time. A back-dated check no longer counts project turns after its `now`. A mapping with no spend key is told that thresholds go under `spend`.
- A folder named like "gemini" or "bard" above a Takeout no longer makes another product's export read as Gemini (#103): detection reads paths from the export folder down, by the names given (a symlink to a Gemini folder is detected by its own name, so one named otherwise is no longer read as Gemini). The Gemini import's docstring now states the known limits of re-importing: a session whose last turn was deleted, a session straddling the export's start, and an older export imported after a newer one. Import exports oldest first.
- The `use` report reads sub-agent runs more exactly (#101). `--since` keeps or drops a subagent with its session, so a family is never cut. Session meta keeps only sub-agent notes: a background shell's note is dropped. A continuation note that reached only the top-level transcript is added to a run the subagent's own copy already counted. Tags are read only outside a note's result, however deeply it nests or wherever it is cut. A killed continuation's status is recorded. `TURNS_VERSION` is 4, so a re-read refreshes session meta.
- `estimate.fit` trusts a line when the data pin its slope down (#86), no longer by the spread of view sizes: the slope's t-statistic must reach 3 (or Student's 95% point at 1–3 degrees of freedom), the slope must be at least 1/6 token per view char, and no one view size may decide it (the size whose re-runs together have leverage above 0.5 is set aside, the rest must fit a line of their own, and the whole slope must agree with theirs). In practice four views are the fewest that fit a line. Views bunched near the view ceiling now fit the line they follow; a line levered by one far view is refused. The ratio fallback takes its intercept from the data (the most that is under every point's cost less what the prior slope says its view adds) instead of the prior's 1100. `fit` reports `slope_t` beside an `ols` line (`None` for an exact fit).

### Added

- Gemini chats from Google Takeout as home `gemini` (#90): `astern.gemini` reads `MyActivity.json` (Takeout's single turns: the prompt after a localized title prefix, the answer's HTML as text), groups turns less than `gap_minutes` (30) apart into sessions, and writes them like the ChatGPT and claude.ai imports, rewriting only what changed. A re-import that regroups turns (a turn joining two sessions, an aged-out first turn, a new gap) moves the sessions it replaced to `<home>/retired/`, and a session is rewritten when any of its turns changes. An importer registry (`astern.importers.IMPORTERS`: name, home, export test, finder, ingest) backs one verb, `astern chat-import`, which tells the export's assistant apart or takes `--source`.

- Topic pages (#91): `astern topics` groups sessions and imported chats into topics (average linkage over tf-idf, terms most sessions share left out) and keeps one living markdown page per topic (decisions, what may still be open, sources), rewritten only when its sessions or their synopses change; ids stay stable while most members stay, `astern topic-rename` names a topic for good, `astern topic-page` prints one. `astern refresh` regenerates them after its sync. Zero tokens. The store gains `topics` and `pages` (markdown).

- Spend thresholds (#92): `astern spend` checks the sessions active in a window, and each project's turns in it, against a `warn` and a `hard` level in tokens or estimated cost from the `spend` section of `~/.config/astern/settings.json`; each crossing writes one event under `<store>/events/spend/`, not repeated until the level clears, for another tool to deliver (`notify=` callback or the folder). `astern refresh` runs the check after its sync and index (a bad settings file cannot stop either); `astern spend-events` lists the events.

- The `use` lens and `astern report use` (#88): per skill, the sessions that loaded it and its loads by the `Skill` tool versus by slash command, plus the listed skills never loaded and the size of the start-up listing; per sub-agent type, spawns, runs (a `SendMessage` continuation is one more), the median final context Claude Code reports (the size of a run's last call, not a cost), median duration, and, from the spawn's own transcript when synced, the tokens it spent and its share of its session's whole family (the session and every subagent, nested ones included). A spawn made inside a subagent is joined to its notification in the top-level transcript by agent id; nothing is read from a notification's quoted `<result>`. Each skill points at the turns that loaded it. Metadata only. Turns gain `commands` and session meta gains `skill_listing` and `agent_results` (a background spawn's figures are read from its `<task-notification>`, including the queued copy that arrives mid-turn); `TURNS_VERSION` 3 makes the next `astern sync` re-read every transcript once (no tokens; judged lenses are not re-run, the turn split is unchanged).

### Changed

- `astern recall` no longer searches the `skills` and `reports` corpora, and its `companions` keyword is gone (#75). Fused at weight 0.5 their best score always sat under the selector's cutoff (none appeared in real recalls), and a search of their own would always return their top hit, since `ir` has no relevance floor for a single corpus. The docs said recall "reaches" them; it did not.

- `astern recall` keeps one hit per session across the grains (#74): the best one stays and the session's other matching grains are listed on it as `also` (grain, turn, pointer), so k slots name k sessions. `ir` is asked for more hits (doubling while fewer than k sessions came back). `--all-hits` (`dedup=False` on `astern.recall.recall`) returns the fused hits as before.

- `astern recall` searches the `episodes` grain by default, beside `session_synopses` and `session_turns` (#55). The grains are fused rank by rank, so while each grain has hits to give every third slot is an episode (the 3rd and 6th at the default k=8; a grain that runs dry gives its slots to the others); a machine that has not built `episodes` searches the other two and says so.

- `sources.load_records` decodes with orjson when it is installed (`pip install astern[fast]`), falling back to `json.loads` for any line orjson rejects (`NaN`/`Infinity`, lone surrogate escapes) and any line with a run of 19+ digits (orjson turns huge ints into floats). Results are identical either way. New keyword-only `loads=` argument injects a decoder; `fast_loads` is the default.

## [0.0.104] - 2026-12-26

### Changed

- refactor(install-skills): place the skills with the shared installer ([#178](https://github.com/addaix/astern/pull/178))

## [0.0.103] - 2026-12-26

### Fixed

- fix(items): read a repository from a web page on GitHub, and refuse what holds no name ([#183](https://github.com/addaix/astern/pull/183))

## [0.0.102] - 2026-12-26

### Fixed

- fix(spend, sync, propose): old copies leave the spend store, an unreadable transcript is named, a quoted marker is no marker ([#177](https://github.com/addaix/astern/pull/177))

## [0.0.101] - 2026-12-26

### Fixed

- fix(why, grep): name the calls left out, repeat a widened group freely ([#176](https://github.com/addaix/astern/pull/176))

## [0.0.100] - 2026-12-26

### Fixed

- fix(chat-import): judge every link on the way to an export, read dates in names, keep a linked manifest ([#179](https://github.com/addaix/astern/pull/179))

## [0.0.99] - 2026-12-26

### Fixed

- fix(effect): a baseline from the period the pattern was found in, and four cases around a second close ([#175](https://github.com/addaix/astern/pull/175))

## [0.0.98] - 2026-12-25

### Fixed

- fix(grep): the rg prefilter keeps lines where a space stands for a line break, a tag or a new block ([#174](https://github.com/addaix/astern/pull/174))

## [0.0.97] - 2026-12-25

### Fixed

- fix(effect): a second close is measured again, and one failing issue does not end the run ([#173](https://github.com/addaix/astern/pull/173))

## [0.0.96] - 2026-12-25

### Fixed

- fix(why): a line without text gets a note, and a long session near the commit is searched ([#169](https://github.com/addaix/astern/pull/169))

## [0.0.95] - 2026-12-25

### Fixed

- fix(items): join by branch or issue number only within the item's repository ([#170](https://github.com/addaix/astern/pull/170))

## [0.0.94] - 2026-12-25

### Fixed

- fix(chat-import): --complete stops when a part of the export was not read ([#164](https://github.com/addaix/astern/issues/164)) ([#166](https://github.com/addaix/astern/pull/166))

## [0.0.93] - 2026-12-24

### Added

- feat(context): say how many tokens a session's last request carried ([#163](https://github.com/addaix/astern/pull/163))

## [0.0.92] - 2026-12-24

### Added

- feat(facts): cache writes kept an hour have a column of their own ([#162](https://github.com/addaix/astern/pull/162))

## [0.0.91] - 2026-12-24

### Docs

- docs(corrections): say what this reading is for, and which number is the measure ([#158](https://github.com/addaix/astern/pull/158))

## [0.0.90] - 2026-12-24

### Fixed

- fix(facts): a subagent's report is a task's, a compaction summary the harness's ([#159](https://github.com/addaix/astern/pull/159))

## [0.0.89] - 2026-12-24

### Added

- feat(facts): what new source files import, and prompts relayed by a connector ([#157](https://github.com/addaix/astern/pull/157))

## [0.0.88] - 2026-12-24

### Added

- feat(facts): a metadata-only index over every transcript ([#156](https://github.com/addaix/astern/pull/156))

## [0.0.87] - 2026-12-24

- why: trace a text, not only a line; instructions: what was in force at a date ([#154](https://github.com/addaix/astern/pull/154))

## [0.0.86] - 2026-12-24

### Fixed

- fix(spend): the nightly check counts what subagents used ([#149](https://github.com/addaix/astern/pull/149))

## [0.0.85] - 2026-12-24

### Fixed

- fix(propose): filter candidates before taking the top ones, and mark those whose issue exists ([#148](https://github.com/addaix/astern/pull/148))

## [0.0.84] - 2026-12-24

### Fixed

- fix(judge): run the judge on the plan whatever the shell exports ([#147](https://github.com/addaix/astern/pull/147))

## [0.0.83] - 2026-12-24

- chat-import --complete refuses unread conversations files; CLI prints on any console ([#146](https://github.com/addaix/astern/pull/146))

## [0.0.82] - 2026-12-22

### Fixed

- fix: chat-import skips odd entries, refuses an incomplete complete export, and is documented as it runs ([#131](https://github.com/addaix/astern/issues/131)) ([#143](https://github.com/addaix/astern/pull/143))

## [0.0.81] - 2026-12-22

### Fixed

- fix(topics): a theme in most sessions stays one topic ([#104](https://github.com/addaix/astern/issues/104)) ([#142](https://github.com/addaix/astern/pull/142))

## [0.0.80] - 2026-12-22

### Fixed

- fix: turns only an older Gemini export holds are added; a late subagent keeps its family in --since ([#127](https://github.com/addaix/astern/issues/127), [#111](https://github.com/addaix/astern/issues/111)) ([#141](https://github.com/addaix/astern/pull/141))

## [0.0.79] - 2026-12-22

- Use report: a nested call held by a fork and its parent is joined in the parent's transcript ([#132](https://github.com/addaix/astern/issues/132)) ([#140](https://github.com/addaix/astern/pull/140))

## [0.0.78] - 2026-12-22

- A far cluster with a nearer view no longer decides the cost line ([#138](https://github.com/addaix/astern/issues/138)) ([#139](https://github.com/addaix/astern/pull/139))

## [0.0.77] - 2026-12-22

- Topic pages: exact averages for small corpora, a warning before a slow run, names that survive a split ([#104](https://github.com/addaix/astern/issues/104)) ([#137](https://github.com/addaix/astern/pull/137))

## [0.0.76] - 2026-12-22

- A far majority of views no longer decides the cost line unchecked ([#134](https://github.com/addaix/astern/issues/134)) ([#136](https://github.com/addaix/astern/pull/136))

## [0.0.75] - 2026-12-22

- conversations: the chats of an export as plain records ([#105](https://github.com/addaix/astern/issues/105)) ([#135](https://github.com/addaix/astern/pull/135))

## [0.0.74] - 2026-12-22

- estimate: anchor the fallback on single-pass calls; a far cluster levers as one place ([#117](https://github.com/addaix/astern/issues/117)) ([#133](https://github.com/addaix/astern/pull/133))

## [0.0.73] - 2026-12-22

- sync reads a subagent's meta.json: a spawn is joined to its transcript by the tool call ([#130](https://github.com/addaix/astern/pull/130))

## [0.0.72] - 2026-12-22

- chat-import --complete: chats deleted in the app leave the home ([#108](https://github.com/addaix/astern/issues/108)) ([#129](https://github.com/addaix/astern/pull/129))

## [0.0.71] - 2026-12-22

- gemini: a newer export rewrites what its own activity covers, past its name's time (part of [#127](https://github.com/addaix/astern/issues/127)) ([#128](https://github.com/addaix/astern/pull/128))

## [0.0.70] - 2026-12-22

- gemini: a Takeout ZIP's export time settles re-import order ([#126](https://github.com/addaix/astern/pull/126))

## [0.0.69] - 2026-12-22

- use report: keep a nested spawn's failed note by its agent-shaped id; end a cut-off note at the next note (part of [#111](https://github.com/addaix/astern/issues/111)) ([#125](https://github.com/addaix/astern/pull/125))

## [0.0.68] - 2026-12-22

- spend: an event is notified as soon as it and its level are kept, so a later failing write cannot leave it stored and never told ([#124](https://github.com/addaix/astern/pull/124))

## [0.0.67] - 2026-12-22

- spend: an event file blocked by a directory is passed over or named; a blocked level stays in at_level ([#122](https://github.com/addaix/astern/pull/122))

## [0.0.66] - 2026-12-21

- Spend check: name an undecodable level file and a directory in place of a store file ([#120](https://github.com/addaix/astern/pull/120))

## [0.0.65] - 2026-12-21

- Spend check: damaged turn data is left out and named, not fatal ([#118](https://github.com/addaix/astern/pull/118))

## [0.0.64] - 2026-12-21

- estimate: fallback anchored on the data's slope at the smallest view; near-equal sizes lever as one ([#116](https://github.com/addaix/astern/pull/116))

## [0.0.63] - 2026-12-21

- Spend thresholds: edge cases from the round-3 review ([#114](https://github.com/addaix/astern/pull/114))

## [0.0.62] - 2026-12-21

- Gemini detection ignores ancestor folders; re-import limits documented ([#112](https://github.com/addaix/astern/pull/112))

## [0.0.61] - 2026-12-21

- use report: --since cuts by family, only subagent notes kept, top-level continuations merged, tags read only outside nested results, a killed continuation's status recorded ([#110](https://github.com/addaix/astern/pull/110))

## [0.0.60] - 2026-12-21

- sync drops a session an imported home no longer holds ([#109](https://github.com/addaix/astern/pull/109))

## [0.0.59] - 2026-12-21

- tooling lens v2: subagents keyed by type, never by prompt ([#106](https://github.com/addaix/astern/pull/106))

## [0.0.58] - 2026-12-20

- Living topic pages over past sessions and imported chats ([#100](https://github.com/addaix/astern/pull/100))

## [0.0.57] - 2026-12-20

- Gemini (Google Takeout) chat import, and an importer registry ([#98](https://github.com/addaix/astern/pull/98))

## [0.0.56] - 2026-12-20

- use lens: skill loads and sub-agent cost per type ([#94](https://github.com/addaix/astern/pull/94))

## [0.0.55] - 2026-12-20

- estimate: trust a line by its slope's significance, anchor the ratio fallback in the data ([#96](https://github.com/addaix/astern/pull/96))

## [0.0.54] - 2026-12-20

- Spend thresholds (warn and hard) per session or project, emitted as events ([#93](https://github.com/addaix/astern/pull/93))

## [0.0.53] - 2026-12-16

- chatgpt-import: a ChatGPT data export as a searchable home ([#89](https://github.com/addaix/astern/pull/89))

## [0.0.1] - 2026-09-07

### Added

- Skeleton package: `sources.py` (homes, session files, raw records), `turns.py` (records → turn records + `session_meta`), `store.py` (`dol`-backed JSON stores under `~/.local/share/astern/`), `ledger.py` (per-session, per-lens idempotency: skip / incremental / full), `judge.py` (the `claude` CLI as the `L`-lens judge, plus a replay judge for tests), `lenses/` registry with the `stats` lens.
- `tools.py`: `sync`, `sessions`, `show`, `lenses` — the SSOT verbs, exposed as the `astern` CLI via `cw`.
- Test suite (`pytest`, `pytest --doctest-modules astern`) with a synthetic-transcript fixture builder; no real transcript is ever committed.
- README describing the pitch, the lens catalogue, the ledger, the seams, and what's deliberately not in astern.
