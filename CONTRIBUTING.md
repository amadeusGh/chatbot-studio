# Contributing

Thanks for taking the time to improve TeleBot Studio. This is a small,
self-hosted project, so the process is deliberately lightweight.

## Development setup

```bash
./scripts/setup.sh
./scripts/dev-api.sh       # terminal 1
./scripts/dev-worker.sh    # terminal 2
./scripts/dev-web.sh       # terminal 3
```

The API listens on `http://127.0.0.1:8000`, the Vite dev server on
`http://localhost:5173` and proxies `/api` to the API.

## Before opening a pull request

- Run the backend tests: `cd backend && python3 -m pytest -q`
- Build the frontend: `cd frontend && npm run build`
- Keep the existing code style (PEP 8-ish, no formatter enforced; Vue single-file
  components with `<script setup>`).
- Keep user-facing copy and code comments in English.
- Add or update tests when behaviour changes.

## Pull requests

1. Fork the repository and create a topic branch.
2. Describe the problem and the chosen approach in the PR.
3. Link related issues.
4. Keep PRs focused. Refactors and feature work should be separate.

## Reporting bugs

Please include:

- steps to reproduce;
- expected vs. actual behaviour;
- OS, Python and Node versions;
- relevant lines from `backend/data/logs/api.log` or `worker.log`
  (redact tokens and personal data).

For security issues, follow [SECURITY.md](SECURITY.md) instead of opening a
public issue.
