<p align="center"><img src="frontend/public/favicon.svg" width="88" alt="RepoLens AI logo: a lens over a small graph of connected nodes"></p>

# RepoLens AI

**Version v0.2.5.** Usable and tested, but early: expect rough edges and changes between releases. Releases are listed in the [changelog](changelog/README.md). The running version is shown in the app's sidebar and on the sign-in page, and returned by `/healthz`.

**Ask your code and documents, find the root cause of a bug, and keep the docs honest.** Point RepoLens at your repositories and documents (README files, Confluence, Jira, Slack, Notion, Google Docs or SharePoint). Answers cite their sources, an investigation ranks likely causes with the code and commits behind each, and wiki pages are flagged when the code they describe changes. It runs on your own machine and needs no language model; connect your own to get better wording, drafts and reviews.

![An investigation: the likely root cause with its file and line, the commit that changed it, a confidence score and the checked citations](docs/images/investigation.png)

<sub>The screenshots use small invented repositories. This investigation ran with no language model.</sub>

**New here?** Try the [quick start](#quick-start) or the [five-minute quickstart](docs/quickstart.md). **Contributing?** See [CONTRIBUTING.md](CONTRIBUTING.md).

## What you can do with it

| You want to | Use |
|---|---|
| Ask how something works, with sources | **Ask** (chat) and **Knowledge** |
| Find why something broke, from a bug report, CI log or Jira ticket | **Investigations** |
| Have failed CI runs and new pull requests looked at as they happen | **Agent** |
| See how repositories depend on each other | **Graph** |
| List every environment variable, command and database table | **Knowledge → Inventory** |
| Get a specialist's review: security, tests, architecture, code, dependencies or docs | **Agent personas** |
| Draft a feature with its tests, to review yourself | **Build a feature** |
| Score how risky a change is and which tests to run | **Change Risk** |
| Keep documentation current, and find who to ask | **DeepMind Wiki** and **Ownership** |

![The Graph page: three repositories, with dashed lines showing which function or package of one uses another](docs/images/graph.png)

**Under the hood:** code, documents, commits, pull requests and tickets go into one hybrid index and a knowledge graph. When models are connected they are routed by how hard the task is, repeated questions can be answered from a local memory, and retrieved context is condensed before it reaches a model. The [architecture guide](docs/architecture.md) explains how it works, [features](docs/features.md) lists what is implemented, and [`evals/`](evals/README.md) holds the benchmark.

**Stack:** FastAPI · LangGraph · PostgreSQL + pgvector · Tree-sitter · Vite + React + TypeScript + Tailwind ·
OpenTelemetry/Prometheus · Docker · Kubernetes · GitHub Actions.

## How it fits together

```mermaid
flowchart LR
  subgraph Sources
    G[Git repositories]:::s --- D[Docs, wiki, Confluence]:::s --- T[Jira, GitHub PRs, CI logs]:::s
  end
  Sources --> I[Indexer<br/>chunks, symbols, commits]
  I --> K[(PostgreSQL + pgvector<br/>hybrid index + knowledge graph)]
  K --> R[Retrieval<br/>keyword + vector + graph]
  R --> A[Agents<br/>investigate, rank, verify citations]
  A --> M{{Model router<br/>your models, by task difficulty}}
  A --> UI[Web app, MCP server, GitHub Action]
  M -.optional.-> A
  UI --> H[Human review]
  H --> F[Reports, runbooks, draft fix PRs]
  classDef s fill:#eef,stroke:#99c
```

Everything left of the model router runs on your own machine without calling any AI service: no model is required for search, ranking or git-history analysis. A model only improves the wording of answers; people confirm findings before anything is published or proposed.

## Highlights

* **Investigations** from a bug report, a CI log or a Jira ticket: ranked causes with cited code, commits and pull requests, an error-against-code reading (KeyError, None, index, divide-by-zero), human review, and reports you approve before they reach Jira.
* **Agent** (off until an admin turns it on): investigates failed CI runs, reviews new pull requests (needs a model), drafts updates for stale wiki pages, and answers `/repolens review` or `/repolens ask <question>` in a pull request comment. It writes to GitHub only when an admin approves a drafted comment from the Inbox. It has daily limits, a pause and a token budget. So far it has not been tested with GitHub delivering to a public address.
* **Jira**: read tickets and comments in the app, run an analysis of what was tried and what is unknown, then investigate with those signals.
* **Local models**: run Gemma, Llama, Qwen or another model with Ollama, LM Studio or any OpenAI compatible server; no key needed, and testing warns when the server cuts long prompts ([details](docs/features.md#local-models-ollama-lm-studio-and-others)).
* **Local search models**: try an embedding model on your own server, compare it with the current one on your repository's past bug fixes, and switch from Settings ([details](docs/features.md#a-local-search-model-chosen-in-the-app)).
* **Models and routing**: connect several models and providers, test each, and give each a tier. Plain tasks go to cheaper models, hard ones to stronger models, with fallback and one-step escalation.
* **Answer memory**: earlier answers to similar questions are shown first and reused when the sources have not changed.
* **DeepMind Wiki**: search by meaning, edit pages in place, a per-repository code atlas, and an at-a-glance card (kind, owner, warnings, commands) for every page.
* **Ask (chat)**: a private chat over your repositories and documents with history, scope, editing, archiving, and a `.txt`/`.log` attachment for debugging; answers cite their sources; a **Gaps** tab lists the questions it could not answer, with a one-click starter page.
* **Graph**: pick repositories, or save them as a named system, and see how they depend on each other. Every link carries its proof: the import line (followed to the class or function it names in the other repository; read for Python, JavaScript/TypeScript, Go, Java, Kotlin, C#, Rust, C, C++, Ruby, PHP, Swift and Scala) or the URL that matches a route the other one serves; calls matched by a name alone are hidden by default. Click a class or function for what breaks if it changes and who to ask, see what other repositories use from one repository, see which dependencies appeared or went away, and ask a question that is answered only from the repositories you chose.
* **Inventory**: the environment variables, commands and database tables found in your repositories, each with its file and line. Pattern based, so a name built at run time is not seen.
* **Measure it on your repo**: tests how often RepoLens finds the files behind your own past bug fixes, on your machine, with a confidence range.
* **Suggested fixes**: a drafted patch for a confirmed cause that a person approves before a draft pull request is opened; never merged.
* **Editor and CI**: an MCP server for Claude Code, Cursor and others, and a GitHub Action that comments change risk on every pull request.
* **Accounts**: profile, device sessions you can end, idle timeout, sign-in rate limiting, and an Insights page for utilisation and AI savings.

![The Inventory tab: environment variables grouped by the file that reads them, with line numbers](docs/images/inventory.png)

## DeepMind Wiki

Open **DeepMind Wiki** in the sidebar to add READMEs, text files, web URLs, Confluence, Jira, Slack, Notion, Google Docs or SharePoint (Sources tab, optionally re-synced on a schedule), then browse, ask, explore concepts, check documentation health, review drift alerts and approve suggested edits. See [docs/features.md](docs/features.md#deepmind-wiki). To try Confluence without an instance: `python -m repolens.devtools.fake_confluence --port 8099 --token demo-token --email demo@example.com` (loopback URLs are accepted only when `REPOLENS_ENV=dev`).

## Quick start

You need only Docker. No clone, no build:

```bash
curl -O https://raw.githubusercontent.com/gnsaddy/repolens/main/docker-compose.release.yml
docker compose -f docker-compose.release.yml up -d      # web http://localhost:8080 , API docs http://localhost:8000/docs
```

Open http://localhost:8080 and create a workspace (the first user is the admin). It runs in development mode with nothing to configure; for anything shared, set `REPOLENS_ENV=prod` and the secrets from `.env.example` first. `REPOLENS_VERSION=0.2.5` in the environment picks another release.

From a clone, without Docker (Python 3.11+ and Node 20+): `./run-local.sh` installs what it needs, starts the API and the web UI on SQLite at http://127.0.0.1:5173, and `./run-local.sh stop` ends it. To build the images yourself: `cp .env.example .env && docker compose up --build`.

Create a workspace on the login page (first user is admin). Add a language-model key under **Settings** (or via `REPOLENS_LLM_*`), upload docs under **Knowledge → Documents**, and **Connect with GitHub** under Settings (device-flow sign-in; register an OAuth App with Device Flow enabled and paste its Client ID) to sync pull requests or use **GitHub Models** as the LLM. Anthropic uses an API key; Claude-subscription and Copilot sign-in are not offered by those vendors for third-party apps. Mount git repos under `./data/local-repos` (mounted at
`/mnt/repos`) or add an https/ssh Git URL. Out of the box `LLM_PROVIDER=heuristic` and `EMBEDDING_PROVIDER=hash` call no AI service:
retrieval, git-history correlation and ranking work without any model (GitHub, Jira and the like still need the network when you connect them); set `anthropic`/`openai` for LLM
narrative synthesis (and `REPOLENS_PRICING_JSON` for cost estimates).

## Develop

```bash
cd backend  && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest
make dev-api      # SQLite, auto-reload       |  make dev-web   # Vite on :5173, proxies /api
make run          # whole stack on PostgreSQL     |  make help      # every target
make check        # before every push: lint, types, tests, build, evals
```

Tests: `pytest` (SQLite) and `REPOLENS_TEST_DATABASE_URL=postgresql+psycopg://... pytest` (pgvector); `npm test` for the UI.

## Deploy

* Kubernetes: `deploy/k8s` (kustomize). Create the secret from `secret.example.yaml` first, set the image owner/host,
  then `kubectl apply -k deploy/k8s`. Uses default-deny NetworkPolicies, non-root pods, read-only root FS.
  The API waits for PostgreSQL before it migrates and starts (init container), the database has a patient startup probe for slow
  disks, and git clones over SSH (port 22) are allowed in addition to HTTPS. To try it on a local cluster (MicroK8s, kind), push
  the two images to a registry the cluster can reach, point `images:` in an overlay at them, create the secret, and apply; the
  namespace enforces the `restricted` Pod Security level and the network policies are enforced when the CNI supports them (Calico).
* HTTPS and GitOps: `docs/operations.md` explains how to attach a certificate (your own, or automatic with cert-manager or Caddy) and how to deploy with Argo CD (`deploy/argocd`, `deploy/overlays`).
* Backups: a nightly `CronJob` dumps PostgreSQL to its own volume; `docs/operations.md` has the restore steps, the secrets you must keep, and `make backup` / `make restore` for Compose.
* CI (`.github/workflows/ci.yml`): lint, mypy, tests on SQLite and pgvector, migrations, frontend lint/type/test/build,
  image builds, Trivy scan. CD (`cd.yml`): after CI passes on `main` (and for a `v*.*.*` tag or manual run on a commit that passed CI), pushes images to GHCR tagged with the app version (and tags the commit `v<version>` the first time, never moving an existing tag) (`0.2.5` until the number changes) (free for public images; see `docs/operations.md`) and, only if the repository variable `DEPLOY_MODE=kubectl` is set, rolls out to a cluster (approval via the
  `production` environment; needs the `KUBECONFIG_B64` secret).

## License
Apache License 2.0, copyright 2026 Aditya Raj (gnsaddy). See [`LICENSE`](LICENSE).

## Security and About
The running app has public **Security** (`/security`, including where each control stands), **FAQ** (`/faq`) and **About** (`/about`) pages, linked from the sign-in screen: what can leave the server, how access and the AI are kept in check, honest limits, and how to report a problem privately. The written policy is [`SECURITY.md`](SECURITY.md).

## Contributing
Contributions are welcome: bug fixes, features, docs, tests and evals. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md) (setup, a map of the code, the checks to run, and a first-contribution path) and the [Code of Conduct](CODE_OF_CONDUCT.md). To report a bug or ask for a feature, use **Report a bug / request a feature** at the bottom of the app's sidebar, or [open an issue](https://github.com/gnsaddy/repolens/issues/new/choose). Security problems go through [`SECURITY.md`](SECURITY.md), not public issues.

## Changelog
Every notable change has an entry in [`changelog/`](changelog/README.md) (`make changelog title="..."` adds one); behaviour and design changes also update `docs/`.

## Configuration & security
See `.env.example` and [`SECURITY.md`](SECURITY.md). Set `REPOLENS_ENV=prod`, a strong `REPOLENS_JWT_SECRET` and
`REPOLENS_SECRET_KEY` for any real deployment.
