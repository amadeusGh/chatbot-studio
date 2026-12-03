<div align="center">

# ChatBot Studio

**The control room for AI Telegram bots.**

Build, launch and supervise bots that keep answering when the AI provider doesn't.

![Status](https://img.shields.io/badge/status-active_development-22c55e?style=flat-square)
![Version](https://img.shields.io/badge/version-1.0.0-6366f1?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3-42b883?style=flat-square&logo=vue.js&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)

<img src="docs/screenshots/hero.png" alt="ChatBot Studio dashboard with bot health, message activity and the reply queue" width="100%" />

<sub>Dashboard · live bot health, message activity, AI queue and the conversations that need a human.</sub>

</div>

> [!IMPORTANT]
> **Project status: active development.** `v1.0.0` is usable end to end, but the
> project is evolving. New providers, deployment options and UI polish are on the
> [roadmap](#roadmap). Star or watch the repository to follow along.

## Why this exists

Shipping a Telegram AI bot is easy. **Operating** one is not.

Most tutorials stop at `getUpdates` → call an LLM → `sendMessage`. Then reality
arrives:

- The worker restarts mid-reply and the user never gets an answer.
- The AI provider has an outage and every new message becomes a dead end.
- A customer asks something the bot gets wrong, and there is no way to step in.
- Nobody can see what the bot said last week, or who changed its prompt.
- Product knowledge lives in a PDF, a Notion page and someone's head.
- There is no audit trail when a bot misbehaves.

**ChatBot Studio is the missing operations layer.** It gives every AI Telegram bot
a durable queue, a crash-safe worker, a knowledge base, conversation history, a
manual takeover path and a full audit trail — behind a fast admin interface you
can actually run.

It is intentionally **self-hosted and single-admin**: your messages, customer data
and API keys stay in your own SQLite database. No SaaS account, no per-message
markup, no vendor lock-in.

### Who is it for

- **Support teams** that want an AI-first inbox with a human escape hatch.
- **Founders and indie hackers** running several Telegram assistants at once.
- **Agencies** that hand over a working bot with an admin panel, not a script.
- **Developers** looking for a realistic FastAPI + Vue reference architecture.

## What makes it different

| | |
| --- | --- |
| **Survives restarts** | Telegram updates, AI jobs and outgoing messages are database rows. The worker recovers stale leases on boot and retries with backoff. |
| **AI is optional at runtime** | If the provider is down, the message is still stored, the conversation is flagged **Needs reply**, and an admin can answer manually or retry the AI later. |
| **Human takeover** | Send a reply as the bot at any point. Pending AI jobs are cancelled and duplicate replies are prevented. |
| **Per-bot knowledge** | Upload `.txt` / `.md` files or write notes in the browser. Content is injected into the system prompt with a configurable character budget. |
| **Outbound broadcasts** | Send one message to all subscribers, recently active users or a tagged segment. Preview the reach, schedule it, and watch delivery progress per recipient. |
| **Cost visibility & budgets** | See tokens and estimated spend by provider, model and bot, plus latency, AI-vs-manual reply share and provider errors. An optional per-bot daily USD budget parks new messages for manual replies once it is exhausted. |
| **Full audit trail** | Every admin, bot, worker and system action is logged with severity, actor and structured details. |
| **No dependency overload** | Vue 3 + Vite on the front end, FastAPI + SQLAlchemy on the back end, raw Telegram Bot API over `httpx`, SQLite in WAL mode. |

## Screenshots

| Conversations & manual takeover | Bot settings |
| :---: | :---: |
| ![Chats](docs/screenshots/chats.png) | ![Bot settings](docs/screenshots/bot-settings.png) |

| AI usage & cost analytics | Model pricing & budgets |
| :---: | :---: |
| ![AI usage](docs/screenshots/ai-usage.png) | ![Settings](docs/screenshots/settings.png) |

| Broadcasts & audience preview | Delivery progress |
| :---: | :---: |
| ![Broadcasts](docs/screenshots/broadcasts.png) | ![Broadcast detail](docs/screenshots/broadcast-detail.png) |

| Audit trail | Mobile layout |
| :---: | :---: |
| ![Activity](docs/screenshots/activity.png) | ![Mobile](docs/screenshots/mobile.png) |

## Feature highlights

### Bot operations

- Create, edit, start, stop, restart and delete bots.
- **Long polling** or **webhook** mode; webhooks are registered and verified automatically.
- Live status (`draft`, `starting`, `running`, `stopped`, `error`) with runtime diagnostics.
- Per-bot Telegram token verification and AI connection test.
- Search, status filters and per-bot counters on the bots page.

### Conversations

- Subscriber and chat list with **All / Needs reply / Archived** filters.
- Incremental message polling every few seconds; older messages load on demand.
- Manual replies sent as the bot, plus retry AI, resolve and archive actions.
- Message statuses (`received`, `queued`, `sending`, `sent`, `failed`, `cancelled`) with errors.
- Deterministic `/start`, `/help` and `/reset` commands.
- **Full-text message search** across a bot's history, with a jump-to-chat shortcut.
- Manual **conversation tags** with colors, plus **canned responses** for quick replies.

### Broadcasts

- Create an outbound campaign for one bot and one audience segment.
- Segments: **all subscribers**, **recently active** (last N days) or **by conversation tag**.
- Audience preview shows the exact reachable count and a sample of recipients.
- Send immediately or **schedule** for a future time; scheduled campaigns can be sent now.
- Delivery runs through the durable outbox at a configurable rate (25 messages/sec by default).
- Live progress, per-recipient status (`pending`, `queued`, `sent`, `failed`, `blocked`, `cancelled`)
  and one-click cancellation of everything not yet delivered.
- Failed broadcasts never re-open a conversation as "needs reply".

### AI and knowledge

- **OpenAI**, **OpenRouter**, **Ollama**, **Anthropic** and any custom OpenAI-compatible endpoint.
- Per-bot model, base URL, temperature, max tokens, history depth and context budget.
- System prompt, welcome message and help message editable from the UI.
- Context files (`.txt`, `.md`, `.rst`) and quick browser notes, with source character counts.
- **Usage analytics**: prompt/completion tokens, estimated USD cost and latency are stored
  for every AI job, with breakdowns by provider, model and bot on the dashboard.
- **Model pricing** editable in Settings (USD per million tokens) with forgiving model-name
  matching, so dated model IDs inherit their base model's price.
- **Optional daily budgets** per bot. When the cap is reached, new messages are flagged
  **Needs reply** instead of calling the provider, and the event is written to the audit log.

### Observability

- Dashboard with active bots, subscribers, messages today and unanswered chats.
- 14-day activity chart and 30-day platform activity view.
- Filterable audit log by actor, bot and severity, with expandable JSON details.
- Per-bot log feed and rotating file logs (`api.log`, `worker.log`, `webhook.log`).

### Reliability

- Single global worker lease with heartbeat and stale-work recovery.
- Durable AI queue and outbound outbox with exponential backoff.
- Retry failed AI jobs from the UI or re-queue them in bulk from Settings.
- Graceful shutdown that releases the lease and resumes cleanly.

### Security

- PBKDF2-SHA256 password hashing with 260k iterations.
- HMAC-signed session tokens with expiry; the SPA logs out on `401`.
- Fernet-encrypted bot tokens and AI API keys; only masked hints reach the browser.
- Per-bot webhook secrets plus Telegram's `X-Telegram-Bot-Api-Secret-Token` header.
- Login rate limiting to slow down password guessing.

## Architecture

```
┌──────────────┐        HTTPS          ┌──────────────┐
│  Vue 3 SPA   │ ────────────────────► │   FastAPI    │
│  (Vite)      │   /api/*  (token)     │   admin API  │
└──────────────┘                       └──────┬───────┘
                                              │ writes intents
                                       ┌──────▼───────┐
                                       │   SQLite     │  WAL mode
                                       │   app.db     │
                                       └──────┬───────┘
                                              │ leases + queues
                                       ┌──────▼───────┐
                                       │   Worker     │
                                       │  (asyncio)   │
                                       └──┬────────┬──┘
                                          │        │
                             Telegram Bot API    AI provider
```

The API never delivers messages to Telegram and never calls an AI provider. It
validates input, persists the desired state and returns immediately. The worker
does the long-running work:

1. Acquires a single global lease (`worker_state.id = 1`) and heartbeats it.
2. Recovers jobs and outbound messages left in flight by a previous process.
3. Runs one polling task per running bot, or registers its webhook.
4. Claims AI jobs with bounded concurrency and writes results into the outbox.
5. Delivers outbound messages with retries, exponential backoff and rate limiting.
6. Advances broadcast campaigns from a snapshot audience into the same outbox, so
   retries, crash recovery and delivery statistics work identically to normal replies.

Because all state is persisted, restarting either process is safe. An admin reply
cancels the pending AI job; guards prevent a late AI response from being delivered
after a human has already answered.

## Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | Vue 3, Vite 6, Pinia, Vue Router, hand-written CSS design system |
| Backend | FastAPI, SQLAlchemy 2, Pydantic 2, Uvicorn |
| Database | SQLite in WAL mode with tuned pragmas and indexes |
| Worker | Async Python, database-backed lease, queue and outbox |
| Telegram | Raw Bot API over `httpx` (no bot framework) |
| AI | OpenAI-compatible and Anthropic HTTP APIs |
| Security | PBKDF2, HMAC-signed tokens, Fernet encryption |
| Testing / CI | pytest, GitHub Actions (backend tests + frontend production build) |

## Quick start

**Requirements:** Python 3.10+, Node.js 18+ (20+ recommended).

```bash
# 1. Install backend and frontend dependencies (creates backend/.venv)
./scripts/setup.sh

# 2. Start the API (terminal 1)
./scripts/dev-api.sh

# 3. Start the worker (terminal 2)
./scripts/dev-worker.sh

# 4. Start the Vite dev server (terminal 3)
./scripts/dev-web.sh
```

Open **<http://localhost:5173>** and sign in with **`admin` / `admin123`**.

> Change the password immediately from **Settings → Security**. The database,
> encryption key and logs are created automatically in `backend/data/`.

### Single-process production mode

```bash
./scripts/build.sh     # builds frontend/dist
./scripts/start.sh     # serves the SPA + API on 0.0.0.0:8000
```

Run the worker separately under systemd, Docker or another supervisor:

```bash
cd backend && python3 worker.py
```

The SPA is served by FastAPI, so a reverse proxy only needs to forward one port.
Put it behind HTTPS before exposing it to the internet.

### Demo dataset

Want the screenshots without connecting real services?

```bash
cd backend && python3 scripts/seed_demo.py
```

The script only runs when the database has no bots. Its credentials are
placeholders, so the demo bot marked as **running** will report an auth error if
you start a worker against it.

## Configuration

Configuration is read from environment variables. The helper scripts load a
root `.env` file automatically; start from the provided example:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATA_DIR` | `backend/data` | Database, logs and secret key directory. |
| `DB_PATH` | `$DATA_DIR/app.db` | SQLite file path. |
| `DATABASE_URL` | `sqlite:///$DB_PATH` | Full SQLAlchemy URL override. |
| `APP_SECRET` | generated file | Signing and encryption key. Keep it stable. |
| `TOKEN_TTL_HOURS` | `72` | Admin session lifetime. |
| `CORS_ORIGINS` | localhost dev ports | Comma-separated allowed origins. |
| `AI_CONCURRENCY` | `2` | Parallel AI jobs per worker. |
| `AI_MAX_ATTEMPTS` | `3` | Attempts before an AI job is marked failed. |
| `OUTBOX_MAX_ATTEMPTS` | `5` | Delivery attempts before a message is failed. |
| `OUTBOX_RATE_LIMIT` | `25` | Maximum outbound Telegram calls per second per worker. |
| `CAMPAIGN_BATCH` | `100` | Broadcast messages kept in flight per campaign. |
| `HISTORY_DEFAULT` | `12` | Messages of history sent to the model by default. |
| `CONTEXT_MAX_CHARS_DEFAULT` | `24000` | Default context budget for new bots. |
| `TELEGRAM_API_BASE` | `https://api.telegram.org` | Override for a local Bot API server or tests. |
| `WORKER_ID` | host + pid + random | Stable worker identifier shown in the UI. |

To reset an installation, stop both processes and delete `backend/data/`. The next
start recreates the schema and the default admin.

## Project structure

```
backend/
  app/
    main.py           FastAPI app and SPA hosting
    models.py         SQLAlchemy models and indexes
    serializers.py    API response shapes
    security.py       PBKDF2, HMAC tokens, Fernet
    routers/          auth, bots, campaigns, context, conversations, logs, settings, stats, webhooks
    services/         telegram, ai, handling, stats, system, logs
  tests/              smoke and campaign tests (pytest)
  scripts/            seed_demo.py
  worker.py           lease, polling, webhooks, AI queue, outbox, campaigns
frontend/
  src/
    views/            login, dashboard, bots, bot detail, broadcasts, activity, settings
    components/       design system + bot tabs
    stores/           Pinia stores (auth, toast, confirm, system)
    lib/              API client and formatters
    assets/main.css   design system and responsive rules
scripts/              setup, dev, build and start helpers
docs/screenshots/     portfolio screenshots
.github/workflows/    CI: backend tests + frontend build
```

## API overview

Interactive documentation is available at **`/api/docs`**. All admin endpoints
require `Authorization: Bearer <token>` except login and the Telegram webhook.

- `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/change-password`
- `GET|POST /api/bots`, `GET|PATCH|DELETE /api/bots/{id}`
- `POST /api/bots/{id}/start|stop|restart`, `POST /api/bots/{id}/test-telegram|test-ai`
- `GET|POST /api/bots/{id}/context`, `POST /api/bots/{id}/context/upload`
- `GET /api/bots/{id}/conversations`, `GET /api/conversations/{id}`
- `GET /api/bots/{id}/messages/search`, `GET|POST /api/bots/{id}/tags`, `GET|POST /api/bots/{id}/canned`
- `POST /api/conversations/{id}/messages|retry-ai|resolve`
- `GET /api/campaigns`, `POST /api/bots/{id}/campaigns/preview`, `POST /api/bots/{id}/campaigns`
- `GET|DELETE /api/campaigns/{id}`, `POST /api/campaigns/{id}/send-now|cancel`, `GET /api/campaigns/{id}/recipients`
- `GET /api/logs`, `GET /api/stats/overview`, `GET /api/stats/activity`
- `POST /api/webhooks/telegram/{bot_id}/{secret}`

## Testing

```bash
# Backend smoke tests (isolated temporary database)
cd backend && python3 -m pytest -q

# Frontend type/template compilation and production build
cd frontend && npm run build
```

CI runs both jobs on every push and pull request. The smoke tests cover auth,
dashboard endpoints, bot creation/update/deletion, context files and broadcast
campaigns (audience, scheduling, cancellation and progress).

## Roadmap

**Shipped in v1.0**

- [x] Admin SPA with bots, chats, context, providers, settings and audit log
- [x] Crash-safe worker with lease, heartbeat and stale-work recovery
- [x] Durable AI queue and outbound outbox with retries
- [x] Manual takeover, AI retry, resolve and archive flows
- [x] Polling and webhook modes with automatic webhook registration
- [x] OpenAI-compatible and Anthropic providers
- [x] Message search, conversation tags and canned responses
- [x] Broadcast campaigns with segments, scheduling and live delivery progress
- [x] Automated smoke tests and GitHub Actions CI

**Next**

- [ ] Docker image and `docker-compose.yml` for one-command deployment
- [ ] Media and file message support
- [ ] Multiple admin accounts with roles and per-bot permissions
- [ ] CSV export for conversations and audit events
- [ ] Optional i18n for the admin interface
- [ ] More charts: response time, retention and provider error breakdown

Have a use case that is not covered? Open an issue and describe the workflow.

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, test commands and pull-request checklist.

## Security

Please do not report vulnerabilities in public issues. See
[SECURITY.md](SECURITY.md) for the private reporting process and deployment
hardening notes.

## License

[MIT](LICENSE) — use it, fork it, ship it.

<div align="center">
</div>
