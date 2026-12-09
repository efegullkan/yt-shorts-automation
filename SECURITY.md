# Security Policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository instead,
with steps to reproduce and the affected version or commit. You will get a reply as soon as possible.

## How secrets are handled

- All credentials (Anthropic, Google, ElevenLabs, Pexels, Pixabay, Wikimedia, database, dashboard password)
  are read from environment variables / `.env`. `.env` is git-ignored; only `.env.example` with empty values is committed.
- The YouTube OAuth client file and per-channel refresh tokens are stored under `data/youtube/`
  (git-ignored) and written with owner-only permissions (`0600`). The client secret is never shown in the dashboard,
  and a channel's token file never contains the client secret.
- The OAuth flow uses PKCE and single-use `state` values that expire after 15 minutes.
- The dashboard binds to `127.0.0.1` by default. If you expose it (`PANEL_HOST=0.0.0.0` or behind a reverse proxy),
  set `PANEL_PASSWORD` and serve it over HTTPS.

## Before you publish a fork

Run a quick check that nothing sensitive is tracked:

```bash
git ls-files | grep -Ei '(^|/)\.env$|client_secret|data/|\.db$' && echo "remove these!" || echo "clean"
```
