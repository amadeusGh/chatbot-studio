# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project adheres to [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- Broadcast campaigns: send a message to all subscribers, recently active users
  or a conversation tag, with an audience preview, optional scheduling and live
  per-recipient delivery progress. Delivery reuses the durable outbox and is
  rate limited to stay within Telegram limits.
- Full-text message search backed by SQLite FTS5, with a jump-to-chat result list.
- Per-bot conversation tags with colors, assignment and filtering.
- Canned responses managed in bot settings and insertable from the chat composer.
- Webhook URL tester that posts a fake update to the registered endpoint.
- AI usage analytics: prompt/completion tokens, estimated USD cost, latency, AI-vs-manual
  reply share and provider error buckets, with breakdowns by provider, model and bot.
- Editable model pricing table (USD per million tokens) with forgiving model-name matching.
- Optional per-bot daily AI budget. Exhausted budgets flag conversations as **Needs reply**
  instead of calling the provider, and log an audit event.

### Planned

- Docker image and `docker-compose.yml` for one-command deployment.
- Media and file message support.
- Multiple admin accounts with roles.
- CSV export for conversations and audit events.
- Optional i18n for the admin interface.

## 1.0.0 — 2026-11-29

### Added

- Admin SPA built with Vue 3, Vite, Pinia and Vue Router.
- Bot lifecycle management: create, edit, start, stop, restart and delete.
- Long polling and webhook modes, including webhook registration and secret
  validation.
- OpenAI-compatible, OpenRouter, Ollama and Anthropic AI providers.
- Per-bot system prompt, welcome/help messages, temperature, token limit,
  history depth and context budget.
- Context knowledge base from uploaded `.txt` / `.md` files and browser notes.
- Subscriber and conversation views with incremental polling, pagination,
  archive and resolve actions.
- Manual admin replies sent as the bot; pending AI jobs are cancelled.
- Durable AI job queue and outbound outbox with retries and backoff.
- Crash-safe worker with a global lease, heartbeat and stale-work recovery.
- Full audit trail with severity, actor, bot and structured details.
- Dashboard statistics, 30-day activity chart and per-bot diagnostics.
- PBKDF2 password hashing, HMAC session tokens and Fernet-encrypted secrets.
- One-process production mode that serves the SPA and the API together.
- Demo seed script, documentation screenshots and CI workflow.

