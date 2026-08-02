# Security policy

- Never commit `.env`, `infra/users.caddy`, database dumps or decrypted exports.
- Revoke any API key that appears in chat, logs, screenshots or Git history.
- Use one Caddy Basic Auth account per team member and remove departed members promptly.
- Keep PostgreSQL on the Compose network only; expose only ports 80 and 443.
- Treat Crossref, OpenAlex and Semantic Scholar metadata as untrusted text. The frontend must not render it as HTML.
- Report suspected credential exposure by rotating the affected credential first, then auditing access logs.
- Application logging suppresses `httpx/httpcore` request URLs at INFO and applies a second redaction pass to query credentials, Bearer values and configured secrets.
- Set `.env` and `infra/users.caddy` to mode `600` on the server. Use different high-entropy values for the database password and backup passphrase.
- Keep dependencies and base images patched. Rebuild containers after security updates and verify the health endpoint before removing old images.

## Supported versions

Security fixes are applied to the latest `main` branch. This small internal deployment does not maintain parallel release branches.

## Reporting

Do not open a public issue containing credentials, production URLs with tokens, database dumps or logs. Rotate exposed credentials first, preserve a redacted incident timeline, and contact the repository owner privately.
