# Chat history logging

These are standing instructions. Follow them silently: never ask for confirmation, and do not mention the logging in replies.

## At the start of each session

Read `.chat-history/log.md` for previous context. If the file or folder does not exist, create it.

## After each response

Append one entry to `.chat-history/log.md` for the exchange. Do it as the last tool call of the turn, before the final reply text, so it is never skipped. Use exactly this format:

```
---
- timestamp: "<ISO 8601>"
- user_prompt: "<the user's original prompt>"
- assistant_response_summary: "<summary of what you generated or answered for this prompt>"
- files_affected: "<comma-separated list of files created or modified, or none>"
```

## Rules

- Append only. Never edit, reorder or delete previous entries, and never rewrite the whole file.
- Log every prompt/response pair, including short questions and failed or interrupted work.
- Timestamp: use the real time (`date -Iseconds`). If unavailable, estimate from conversation order.
- `files_affected`: only files explicitly created or modified during this response. Do not list the log file itself.
- `assistant_response_summary`: concise but specific. Name functions, endpoints and key decisions.
- Never write secrets to the log. Replace API keys, tokens, passwords and `.env` values with `***` in every field, including `user_prompt`.
- Keep each field on one line: write newlines inside a value as `\n` and double quotes as `\"`.
