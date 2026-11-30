# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
the project adheres to [Semantic Versioning](https://semver.org/).

## Unreleased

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

