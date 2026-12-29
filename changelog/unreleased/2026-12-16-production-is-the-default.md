# Production is the default, with real secrets

### Changed
- RepoLens starts in production mode unless `REPOLENS_ENV=dev` is set. There is no built-in signing secret any more.
- Production refuses to start unless `REPOLENS_JWT_SECRET` is at least 32 characters and not an example value, and `REPOLENS_SECRET_KEY` is set to a Fernet key different from it. The error says what is missing and how to make it.
- Docker Compose (both files) runs production and keeps its secrets in a new `secrets` volume: secrets that are not set in `.env` are generated there on first start (`REPOLENS_SECRETS_FILE`). The API port is published on 127.0.0.1 only, and the HTTPS overlay does not publish it at all. Jaeger's ports are on 127.0.0.1 too.
- Dev without a signing secret generates one into `./data/secrets.env` instead of using a known string. `./run-local.sh`, `make dev-api` and the browser tests set dev as before.

### Security
- Before, a server started without settings ran in dev mode with a published signing secret, so anyone could forge sign-in tokens, the SSRF guards were off, and the encryption key for connection secrets was derived from that secret. The Compose files published the API on every interface, and behind the HTTPS overlay a direct caller could choose its own `X-Forwarded-For` and get round per-address limits.

### Upgrade notes
- Kubernetes: set `REPOLENS_SECRET_KEY` in `repolens-secrets` if it is empty. Connection secrets saved before are still read through `REPOLENS_SECRET_KEY_LEGACY_FALLBACK` (on by default) and are re-encrypted with the new key when saved again.
- Docker Compose: use the new compose file with the new images (older images do not have `/data/secrets`). Everyone signs in again once. Back up the `secrets` volume. To stay on dev mode on a laptop, set `REPOLENS_ENV=dev` in `.env`.
- The API docs at `:8000/docs` are only served in dev.
- See docs/operations.md, "Upgrading to separate secrets".
