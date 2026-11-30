# Security policy

## Supported versions

The project is in active development. Security fixes are applied to the `main`
branch; there are no maintained release branches yet.

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Use GitHub's private vulnerability reporting
(**Security → Report a vulnerability**) if it is enabled for the repository.
Otherwise, contact the maintainer through the email address listed on their
GitHub profile and include:

- a description of the issue and its impact;
- reproduction steps or a proof of concept;
- affected version/commit;
- any suggested mitigation.

You can expect an acknowledgement within a few days. Please give the maintainer
a reasonable window to ship a fix before disclosing the issue publicly.

## Deployment notes

TeleBot Studio is a single-admin, self-hosted application. Before exposing it to
the internet:

- serve it over HTTPS behind a reverse proxy;
- change the default `admin` / `admin123` credentials immediately;
- keep `backend/data/` (database, `secret.key`, logs) out of version control and
  backed up securely;
- restrict access to the admin panel, for example with a VPN or an allow-list;
- rotate Telegram bot tokens and AI API keys if you suspect a leak.
