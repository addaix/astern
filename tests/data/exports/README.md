# Shared export fixtures

One small synthetic export per assistant, and `expected.json`: what a reader must make of each. `tests/test_conversations.py` checks `astern.conversations.iter_conversations` against it. A copy of this parsing that lives elsewhere can be checked on the same files.

- `chatgpt/`: numbered parts beside `chat.html`, one conversation in both parts (the first copy counts), an edited prompt, a regenerated answer, a hidden message, a system message.
- `claude_ai/`: a message whose text is in `content[]`, an empty message, a conversation with no message, a time with an offset.
- `gemini/`: Google Takeout's `MyActivity.json`, newest first, with an entry that is no prompt. Expected here: one record per prompt, oldest first, with neither id nor title, which Takeout does not give (each reader makes its own).

Times in `expected.json` are in UTC. The text of a message is compared without the white space around it.
