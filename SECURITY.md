# Security

Report a vulnerability privately to the repository owner (GitHub: **Security → Report a vulnerability** when enabled).
Do not open a public issue.

If a token, key or session file leaks: revoke it first (BotFather `/revoke`, Telegram **Devices**), then remove it from
the history. The bot token, the database URL, the Healthchecks ping key and the Sentry DSN are secrets. They live in
`.env` or in sops files, never in the repository, logs or error reports. Error reports must not carry local variables or
message texts (the Sentry configuration is the one to keep, see the operations notes in `AGENTS.md`).
