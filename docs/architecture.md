# Architecture

Modular monolith: one FastAPI app, in-process background workers, PostgreSQL + pgvector (SQLite in development).

```
Vite/React SPA ──/api──▶ FastAPI ──▶ LangGraph RCA workflow ──▶ retrieval (pgvector + FTS + symbols + git history)
                           │                                   └▶ LLM adapter (optional) ─▶ usage events
                           ├▶ indexer (git → tree-sitter chunks → embeddings, incremental by content hash)
                           ├▶ Jira / Confluence / Bitbucket / GitHub / Slack / Notion connectors
                           ├▶ model router ─▶ providers (Anthropic, Gemini, OpenAI-compatible) ─▶ usage events
                           ├▶ answer memory + agent digests (cache table)
                           ├▶ wiki (document intelligence, atlas, proposals, drift)
                           └▶ sessions + policy gateway + audit log
```

## RCA workflow (`backend/repolens/agents/workflow.py`)

`planner → gather → rank → (enough evidence? else gather, max 2 loops) → synthesize → report → verify`

* **gather** (scout/cartographer/historian): hybrid chunk search (RRF over vector + lexical, symbol boost), stack-trace
  frame lookup, commits touching suspect files, prior incidents from memory, static callers.
* **rank**: deterministic, auditable scoring → hypotheses with confidence capped at 0.92. It is a heuristic score, not
  a probability; the UI says so.
* **synthesize**: the only LLM step, optional. Offline (`heuristic` provider), over-budget or failing → deterministic
  narrative. Responses are cached by (prompt version, model, repo SHAs, prompt hash).
* **verify**: every cited chunk/commit is re-checked against the index; unverifiable evidence is dropped.
* Root cause stays `unconfirmed` until a human confirms; confirmation promotes the incident to verified memory.

## Facts vs. inference
Evidence carries `provenance` (`retrieval`, `git`, `static_analysis`). LLM text only appears in the narrative.

## Telemetry
Every model/embedding call → `llm_call_events` (tokens, latency, cache hit, cost from versioned pricing, usage source).
Local embeddings are tagged `usage_source=local`; cache savings are tagged `estimated`. HTTP metrics at `/metrics`
(Prometheus), traces via OTLP when `REPOLENS_OTLP_ENDPOINT` is set.

## Knowledge base and graph

Everything searchable lives in one chunk table (`code_chunks`), tagged `chunk_type`: code symbols, **doc sections**
(heading-aware: `parent_symbol` holds the heading path), config/blocks and **pull requests** (`pr`).

Sources: git repositories (docs + code + commits + diffs), **uploaded document collections**
(`Repository.source = "docs"`, full text in `documents`) and GitHub pull requests (`services/pulls.py`).

The graph (`kg_nodes`, `kg_edges`, built by `services/graph.py` after every index) has deterministic node ids, so
re-indexing one repository never orphans edges owned by another.

| Edge | Meaning | Provenance |
|---|---|---|
| `CONTAINS` | file → symbol, class → method, doc → section → subsection | static_analysis / doc_link |
| `IMPORTS`, `CALLS`, `TESTS` | resolved imports, call sites (same file > imported file > repo > org-unique), test→code | static_analysis |
| `LINKS_TO` | doc links `[x](../a.md#h)`, `[[wiki]]` → file/section | doc_link |
| `MENTIONS` | doc/PR text naming a symbol or path (backticks, CamelCase, snake_case) | doc_mention / github |
| `MODIFIES` | commit or PR → file | git / github |
| `INCLUDES` | PR → commit | github |
| `RELATED_TO` | doc section ↔ code/section by embedding similarity (threshold, top-k) | semantic |

Retrieval (`services/knowledge.py`): hybrid search → each hit annotated with its graph connections → results expanded
through high-weight edges (`via_graph`) → `ask` builds numbered sources, answers with an LLM (citations checked) or
falls back to extractive passages when no model/budget is available. The RCA workflow's Cartographer step uses the
same graph to attach documentation, tests and the PR behind a suspect commit as evidence.

## Agent setup scan
`services/agent_setup.py`. `indexer` calls `_scan_agent_setup` after the graph is built, in its own savepoint, so a failure is logged and the index still finishes. `kind_of(path)` sorts a file into instructions, settings, MCP or hook (nested paths count). `scan_files` runs the rules (AS101 secrets via `redact_stored`; AS2xx commands in hooks, settings and MCP servers; AS3xx planted or hidden instructions; in instruction files `_orders` skips a match that the text forbids, such as "never run ..."; AS4xx permissions in `.claude/settings*.json`; AS5xx MCP servers) and returns at most 100 `Finding`s, deduplicated and sorted by severity. `_show` masks secrets and writes invisible characters as `<U+XXXX>`. The result is one `cache_entries` row keyed `agent-setup:{repo_id}` (task `agent_setup_scan`, no expiry, so no migration), read by `GET /api/repositories/{id}/agent-setup`, added by `prompt_block` to the security auditor's prompt as data, and removed by `forget` when the repository is deleted. `risk._sig_sensitive` scores an agent setup file as fully sensitive before the documentation-file skip, so a change to `CLAUDE.md` is not discounted as docs.

## Change-risk scoring (Oracle)
`services/risk.py`: R = 100 · Σ wᵢsᵢ over size 0.15, dependency centrality 0.20, public interfaces 0.10, historical defects
0.20, test gap 0.15, sensitive paths 0.10, similar past changes 0.10 (each sᵢ ∈ [0,1]). Hunks from `git diff -U0` map a
change to the symbols it edits; the knowledge graph supplies dependents (incl. other repositories), tests and docs.
History/similarity signals only use commits older than the assessed one (no look-ahead). Refs are resolved to SHAs before
git sees them. Output always carries evidence, model version and limitations; levels: <25 low, <50 medium, <75 high.

## Access control
`Repository.visibility` is `org` or `restricted`; `repo_access` lists granted users (admins always pass). `scope_for(db,
principal)` returns a `Scope` (None = unrestricted; an empty scope means *nothing*, never "everything"). It is applied at
the lowest practical level: repository lookups, `search_chunks` repo filters, graph queries (nodes whose repository is
out of scope disappear together with every edge touching them, and paths never route through them), investigations
(visible only if every repository in their evidence is in the viewer's scope), memory (entries carry the repositories
they were derived from), risk dependents and dashboard counts. `tests/test_access.py` crawls the read endpoints as a
non-granted user and asserts the restricted repository never appears.

**Roles.** `policy.ACTION_MIN_ROLE` maps each action to the lowest role that may do it (`user.list` is admin: the list holds everyone's
email, role and sign-in method, and only the repository Access panel needs it). A handler calls `authorize(db, p, action, ...)`, which
raises 403 and writes an audit event for allowed and denied calls. `tests/test_role_matrix.py` builds a schema-valid request for every
operation from the OpenAPI document and calls it as viewer, member and admin on a real workspace. A 2xx counts as allowed (a 404 or 422
can come before the check). It compares the lowest successful role with the one the code declares (`authorize` actions, `require_role`),
fails on any server error, and pins the lists of reads that are open to viewers, member-only and admin-only. A second test uses real
objects (an investigation, a saved question, a skill, a collection, a user) to confirm a viewer or member gets 403 and nothing changes.
`test_every_mutating_operation_runs_a_policy_check` now discovers every module in `repolens/api` instead of a hand-written list. About 30
operations validate the request or look up the object before they check the role, so a lower role gets 404 or 422 for an id that does
not exist and 403 for one that does; ids are random, so this is not a way in.

## Evaluation
`repolens/evals` generates seeded synthetic repositories with injected regressions and runs six ablation configurations
plus the Oracle; see `evals/README.md` for results and limits.

## Provider settings
`/api/settings/llm` (admin): provider, model, base URL, API key (Fernet-encrypted, never returned), optional prices that
override the env pricing for cost reporting. Resolution order: organisation setting → `REPOLENS_LLM_*` env defaults.
GitHub: **Connect with GitHub** uses the OAuth *device flow* (`/api/github/oauth/device/{start,poll}`) with an OAuth App
the admin registers (Client ID only, no secret, no redirect URI). The device code stays server-side (`oauth_flows`), the
resulting token is Fernet-encrypted and never returned; a personal access token remains available as a fallback.
`github-models` is an OpenAI-compatible provider (`https://models.github.ai/inference`) that defaults to the connected
GitHub token, so no second key is needed; whether a given OAuth token is entitled to GitHub Models is verified with the
*Test connection* button rather than assumed.

### Why not "Sign in with Anthropic / Copilot"
* **Anthropic** only offers API keys to third-party apps; Claude subscription OAuth tokens are restricted to Claude Code
  and claude.ai under Anthropic's terms, so RepoLens takes an API key (stored encrypted) and never subscription tokens.
* **GitHub Copilot** has no public API for third-party apps. Community clients reuse VS Code's client ID and a private
  token endpoint, which is undocumented and may breach GitHub's terms, so it is deliberately not implemented. GitHub
  Models is the supported way to use GitHub-hosted models.

## Model registry and routing
`services/llm_router.py`, `services/llm.py`. An organisation can connect several providers (`llm_connections`, keys
Fernet-encrypted) and several models per provider (`llm_models`, each with a tier: light, standard or strong, an enabled flag
and optional prices). A model is saved only after it answered a live test on the server. Each call carries a `Task`
(kind, prompt size, evidence count, stack trace, repositories, retrieval confidence). `decide()` starts from the kind's
default tier, moves up one tier when the task scores two or more complexity points, moves down one tier in *savings mode*
when it scores none, and uses the cheapest tier when the monthly budget is nearly spent. The result is an ordered chain: the
wanted tier by price, then the nearest tiers preferring stronger. `LLMClient.complete` walks the chain on provider errors and,
when a `validate` callback rejects an answer, retries once with the next stronger model. One model means no routing, so the
original single-model behaviour is unchanged. Every call is a usage event with its own model and price.

**Local models** (`services/local_models.py`) are the OpenAI compatible provider at a local address, not a provider of their own, so routing, usage and answer memory treat them like any other model. The module decides what is local, when a key may be empty, which addresses production may call (`validate_model_url`) and the context probe: 1,200 short numbered lines behind a random line, so no prompt cache can shrink the count, and a warning when the server reports fewer than 6,000 prompt tokens.

**Search model** (`services/search_models.py`, `services/embeddings.py`). `effective(db)` answers which embedder is in use: the one row of `search_model` when an admin chose a local model, otherwise `REPOLENS_EMBEDDING_*`. `Embedder(db)` reads it through the caller's own session (a second session could disturb the caller's transaction, and a test fails if app code creates an embedder without one); a failed query is raised, never answered with the default, which would mix vectors. A change computes all new vectors from stored text into memory (4 bytes a number), then in one transaction: on PostgreSQL lock the four vector tables against writes (60 second lock timeout), embed rows added meanwhile, clear the answer memory, resize the columns and rebuild the HNSW index if the size differs, write the vectors and save the choice. Graphs are rebuilt afterwards. An index run that finds the model changed under it makes that repository's vectors again; if the size changed on PostgreSQL the run fails instead and is indexed again. The reembed tool uses the same path. The comparison (`services/measure.py`) runs the bug suite once per model in a separate process, passing a server key only through that process's environment.

## Answer memory and shared context
`services/answer_memory.py`. A model-written answer is stored (`answer_memory`) with the question's embedding, the answer
and sources, and a *fingerprint* of the indexed sources it relied on (repository ids, indexed commit, chunk and file counts,
document content hashes). Lookup matches a new question by embedding cosine (default 92%) or by overlap of content words
(80%), only within the same access scope key and fingerprint, and only inside the time to live, so re-indexing or editing a
page retires the entry. `similar()` returns near matches for the UI to show before the model answers. `browse()` lists and
searches entries (deep search also reads the answer text); `build_skill()` packages a selection as a `SKILL.md` with secrets
redacted. Retrieved context is condensed before it is sent (`services/context.py`: duplicates dropped, lines that match the
question kept), and a finished investigation publishes a digest (`services/agent_context.py`) that the runbook writer reads
instead of the whole evidence. Memory and digests live in the application database rather than Redis (see features).

## How an answer is built
One function, `knowledge.retrieve_checked` (`retrieve` is the same without the report), decides what an answer is built from. Ask chat
and `knowledge.ask`, which the Knowledge page, the DeepMind Wiki, MCP and the full quality runs call, all use it, so a retrieval check
tests exactly what an answer sees. It runs the hybrid search, then
**joined names**: code often writes two words as one (`ratelimit.py` for "rate limiting", `signin` for "sign-in"), which a search on the words
never finds because prose that spells it out outranks it. `walkthrough.joined_pairs` joins neighbouring words of the question, and
`joined_terms` keeps only the joined names that occur in a file path or symbol name in the index. They get their own search; the chunks
whose file or symbol name contains the name (up to three) and their direct neighbours in the code graph, who calls them (up to two), are
woven in after the best match (`knowledge._joined_hits`, `_with_joined`). With no joined name in the index nothing extra runs. Then
`services/walkthrough.py` classifies the question (`task_kind`: *lookup*, *explain* or *build*). For explain and build questions
`route_sources` adds the routes the question is about (the `routes` chunks written at index time by `services/routes.py`), each
followed by its handler and the functions the handler calls, permission checks first. Routes are scored by their path (twice) plus
the question's words in the handler body. Equal scores are ordered by how often the handler uses those words (`_mentions`), and the
top `MAX_ROUTES` are taken from different files first (`_spread`, one per file, then the best of the rest), so one module of
near-identical routes, such as a SCIM copy of the user routes, cannot fill every slot. The route sources go ahead of the ordinary
results (`merge`). Then it measures **coverage** (a joined name found in a source covers both of its words): the share of the question's key words (`walkthrough.key_words`, stemmed the same way as
the text) that the six best sources mention. Below 60% it searches **once more**, wider and with the missing words in other forms
(assign: assigns, assigned, assigning), and keeps whichever pass covers more. No model is called, so the same question always gets the
same sources, and the response says whether it searched again (`retrieval`: coverage, missing words, refined). If the sources still
miss most of the question the chat and Knowledge page say so. The prompt then gets the add-on for the kind of question (walkthrough steps, or build-from-conventions), and
the best one or two approved **skills** (`services/skills.py`, table `skills`, migration 0024): guidance in a marked block that says it cannot override the
citation, secret or untrusted-source rules. Matching skills use their own words, not retrieval's. If the model call fails, the
reason is reported (`describe_failure`), never a list of loose passages passed off as an answer.

After the model answers, `services/name_check.py` looks for **names that do not exist**: file paths, routes and functions the answer
states outside code blocks. A name is fine if it appears in the sources or the question, or anywhere in the indexed repositories
(one lookup each against `code_chunks`, within the person's access); only a name found nowhere is reported (`unsupported_names`, an amber
"Check these names" badge in the chat). Build requests are skipped, since they write new names on purpose. No model is called.

Saved answers are keyed on `answer_memory.PIPELINE`, the access scope and the skills used (`skills.fingerprint`), so changing how
answers are produced (bump `PIPELINE`) or adding a skill never replays an older answer; build requests are never replayed.

**Quality checks** (`services/golden.py`, tables `golden_questions` and `golden_runs`, migration 0025). A saved question lists files a
good answer must be built from (a path fragment is enough) and words it must contain. A *retrieval* run calls `retrieve` and checks
the files, needs no model and is free; a *full* run calls `ask` with the memory bypassed, also checks the words, and is limited to
20 questions (`MAX_FULL`). Every run stores a fingerprint of the index, the skills, `PIPELINE` and the search model, so a drop in the
pass rate comes with which of those changed since the previous run.

*Automatic runs* (migration 0026 adds `golden_runs.trigger`: `manual` or `reindex`). `api/repos._run_index` calls `golden.after_index(org)` when an
index completes. Repositories often finish together, so each call replaces a pending `threading.Timer` for that organisation
(`auto_quality_delay_s`, default 120 s) and only the last one fires; with inline jobs (tests) it runs at once. `auto_run` then does nothing
unless the workspace has saved questions, no repository is still `indexing` (that index will call `after_index` itself), and the fingerprint
differs from the last completed run's, so an index that found nothing new changes no answer and costs nothing. It starts a free retrieval run
as user `""` (unrestricted scope, like a webhook; the run is visible to admins) and logs a warning with the count when questions that passed
before now fail. It never calls the model; `auto_quality_checks=false` turns it off.

**Independent review** of an investigation is off by default and switched by an admin (`llm_settings.independent_review`, read by
`llm_router.review_enabled`). It is advisory: its result is recorded in `verification.review` and shown in the report, and it never
changes the confidence or the ranking.

## Investigation lifecycle
`services/investigations.py`. Runs are queued in the `jobs` table (see Background work below). A run is stopped when it
exceeds `REPOLENS_INVESTIGATION_TIMEOUT_S` (checked between workflow steps) and marked failed; a background sweep in
`main.py` also fails a hung run, and on start a run that has no job left (queued by a version that kept work in memory), and `POST /investigations/{id}/rerun` starts a
failed one again. `services/cause_hints.py` reads KeyError, None/undefined attribute, IndexError and ZeroDivisionError
messages against the retrieved code to name the exact lines and the producer that lacks the value, with no model; when a model
is connected the finding is added to its prompt. `services/jira_analysis.py` distils a ticket's description and comments
(signals, what was tried, proposed cause, workarounds, fixes, open questions, gaps) and seeds the investigation query.

`services/jira_analysis.compare` finds what several tickets share (errors, files, symbols, components) and flags likely duplicates
(similar summaries, or the same error in the same file); `api/jira.py` serves the batch endpoints (at most ten tickets, each ticket
fetched once). The UI shares one ticket browser (`JiraIssueBrowser`) between the Jira page and the Investigations picker.

`services/dashboard.py` builds the dashboard's attention list, 14-day trend, AI summary, knowledge snapshot and activity feed from existing
tables (served by `GET /api/dashboard/insights`, slower than the headline `GET /api/dashboard`, so the UI polls it less often).

Night mode is `html.dark` (`lib/theme.ts`): `index.css` re-points the colour variables Tailwind's utilities read (canvas, surface,
ink, the slate scale and the tinted badge colours), restores the light values inside the sidebar, and lets `bg-white` follow the
surface colour. The preference lives in `localStorage` and the device setting is followed while it is "system".

## DeepMind Wiki internals
`services/docs.py` splits Markdown, RST and text by heading, then splits long sections at paragraph boundaries (never inside a
fenced block or a table, repeating the last plain paragraph for context). `services/doc_intel.py` classifies each page
(runbook, incident, decision record, API reference, design, how-to, changelog, README) from its name, title and body and extracts
purpose, warnings, owners, commands, endpoints and settings. `services/wiki.py` builds the tree, page view, concept index,
health report, search (`/wiki/search`) and the per-repository atlas (modules, most connected symbols, documentation coverage).
Pages in documentation collections can be created and edited in place (`PUT /wiki/page`); synced pages stay read-only.

## Accounts and sessions
Every sign-in creates a `user_sessions` row and the token carries its id (`sid`). `current_principal` rejects a token whose
session was revoked or has been idle past `REPOLENS_SESSION_IDLE_MINUTES`. People list and end their sessions, sign out
everywhere else, and change their password (which ends the other sessions) under `/api/auth`. `services/ratelimit.py` pauses
sign-in after repeated failures per account and address. `/api/metrics/overview` aggregates content, work done, AI use,
savings and activity for the Insights page.

`services/totp.py` implements RFC 6238; `services/account_mfa.py` accepts a code or a recovery code at sign-in; `services/auth_tokens.py`
issues and redeems invitation and reset links (`auth_tokens`, hash only); `api/account.py` holds People, invitations, resets and the
authenticator endpoints; `api/audit.py` serves the admin audit log.

`services/retention.py` is the daily sweep (background task in `main.py`, also `POST /api/settings/retention/run`);
`devtools/delete_workspace.py` removes one workspace and everything that references it.

`services/mcp_server.py` is a small Model Context Protocol server (initialize, ping, tools/list, tools/call, batches, notifications)
whose tools call the existing endpoint functions in-process with the caller's `Principal`, so permissions, repository scope and
audit are the same as in the web app. `services/api_tokens.py` and `ApiToken` back personal access tokens (`rlp_` prefix, hash only);
`current_principal` maps a read token to the viewer role and a write token to at most member.

`services/pr_report.py` turns a change (file names and counts) into the comment Markdown using `risk.assess`, `ownership.experts` and the
graph; `integrations/github-action/review.py` (standard library only) reads the PR's files from GitHub, calls
`POST /api/risk/pr-report` with a read token and keeps one sticky comment up to date.

## Suggested fixes
`services/fixes.py` builds a fix from a confirmed investigation: it reads the evidence files at the indexed commit, asks the `fix-writer`
task (strong tier of the model router, strict JSON of `{path, old, new}` replacements) or falls back to a template over
`cause_hints`, applies the replacements (each `old` must occur exactly once; forbidden paths are refused), computes the unified diff
with secrets masked, checks Python syntax with `ast.parse`, and stores a `FixProposal` (migration 0020). `api/fixes.py` lists, reads,
serves the patch and records the decision; approval re-reads the files from the default branch through the GitHub write helpers,
re-applies the edits and opens a draft pull request, or fails without writing anything if they no longer apply. Before writing,
`GitHubClient.is_public` reads `GET /repos/{repo}`; the fix view exposes it as `target_public` (null when unknown), and the decision
endpoint answers `409` for a public target unless the body has `confirm_public: true`. `pr_report.build(public=True)` is the strict
variant of the pull request comment (score, signal names and the pull request's own files only), chosen by the Action's `public` flag.

## Chat
`ChatThread` and `ChatMessage` (migration 0021) hold a person's conversations; every endpoint in `api/chat.py` looks a thread up by id **and owner** and answers 404 otherwise. `services/chat.py` answers a message: it builds a search query from the question, the errors and code names found in an attached log (`error_lines`, `extract_stack_refs`) and, for a short follow-up, the previous question, searches with the asker's repository scope (`knowledge.search`, the same retrieval as Ask), and builds the numbered sources with `knowledge.sources_from`. With a model, the prompt has SOURCES, the ATTACHED FILE (head and tail), the last six turns and the QUESTION, under a system prompt that calls all of that untrusted data; the reply must cite sources unless fallback is on, unknown citations are flagged, and a model failure falls back to the extracted answer. The model is not called when there are no sources, no attachment and fallback is off. Editing a question deletes the later messages and answers again. Sources are stored with each answer and filtered by the viewer's current scope when a chat is read.

## How a document, such as a PDF, becomes knowledge
1. **Upload and extraction.** A PDF is read page by page with `pypdf` (`services/importers.py`); only pages with selectable text count, a scan with no text layer is skipped, and nothing reads text out of pictures. Each page becomes a `## Page N` section of one Markdown document with a short "Imported from" note. Word, Notion and CSV files take the same route.
2. **Keeping the text literal.** PDF and Word text is prose or code, not Markdown, so it is escaped as it is written: `[`, `]`, `*`, backticks and `~` are escaped, and a line that begins with `#`, `>`, a dash, a number and a dot, or a row of dashes is escaped, so a code listing like `tensor([[1, 14350]])` is never read as a link to a page called "1, 14350" and a `# comment` line is never a heading. The link detectors also ignore escaped brackets. Only our own `## Page N` markers (and Word's real headings and lists) are structure.
3. **Storing.** The Markdown is masked for secrets (`redact_stored`) and saved as a `Document` row in the collection (`path`, `content`, a content hash). The original file is not kept, only this text. Uploading the same file again changes nothing, and a changed file replaces the text.
4. **Splitting.** The indexer (`services/docs.py`) cuts the text at headings, so a PDF becomes one section per page. A section longer than 80 lines is cut at paragraph boundaries into parts of about 60 lines with an 8-line overlap, and code blocks and tables are never cut in the middle. Each part is a chunk with its heading path, line range, the code names it mentions and the links it contains.
5. **Making it searchable.** Each chunk gets a vector (the local `local-hash-v1` embedder: words and word pairs hashed into 256 numbers, with no model involved) computed from its file path, heading and text (first 6,000 characters), and a full-text entry. On PostgreSQL the vectors sit in pgvector with an HNSW index.
6. **Connecting.** The graph builder adds a `doc` node and a `section` node per chunk, `CONTAINS` edges, `LINKS_TO` for links between documents, `MENTIONS` where a section names a function, class or file in a repository, and `RELATED_TO` edges between sections and code whose vectors are close (similarity at least 0.30, at most 3 per section; skipped for very large collections).
7. **Asking.** A question is turned into terms and a vector. Search runs two ways, by vector similarity (cosine, at least 0.15) and by keyword, and the two ranked lists are merged by reciprocal-rank fusion with small boosts for a name or path match. The top 30 are re-scored lexically (BM25 and how close the question's words sit to each other), and the best eight become the sources, each with its file, heading and lines, plus the graph connections around them.
8. **Answering.** With **no model**, the answer is the most relevant passages, labelled as extracted and not generated, each cited as `[S1]`, `[S2]`. With a model, the sources are condensed to a character budget and sent with the question, the model must cite `[S#]`, a citation to a source that does not exist is flagged, and repeated questions are answered from memory while the sources are unchanged.

Limits that follow from this: the built-in vector captures word overlap, not meaning, so a question worded very differently from the page ranks lower (measured: 42% first-place on re-worded questions against 96% on exact ones; a real embedding model helps, see `evals/README.md`); text extraction loses layout, so tables and figures in a PDF may come out as plain lines or not at all; headings in a PDF are not recognised (only page boundaries are), so sections are pages; and a scanned PDF has no text to read.

## Keeping indexes fresh
`services/index_jobs.py`. `api/repos._run_index` hands each finished run to `after_run`. A `failed` run whose error can pass by itself
(`retryable`: anything that does not match `PERMANENT`, such as a wrong path, branch or credentials) schedules a daemon `threading.Timer` for the
next delay in `index_retry_delays` (default 60 s, then 300 s), with at most one pending retry per repository, reset on success. When it fires it
indexes again only if the repository is still in the error state. `main._auto_reindexer` runs `daily_pass` every `auto_reindex_hours` (24, first
pass 15 minutes after start-up). `changed()` is true for a repository whose last index failed, that never finished, that has said "indexing" for
over three hours (the server stopped), or whose branch head differs from `indexed_sha` (`gitops.remote_head`, a `git ls-remote`, for clones; the
local branch head for local paths). One that cannot be reached is left for the next pass. Each check saves
`repositories.last_checked_at` and `check_error` without moving `updated_at`; a missing branch (no commit reported) counts as a failure.
`services/check_errors.explain` turns what git said into a plain reason before it is stored: it repeats only the host or the local path,
and an unrecognised error is quoted as one line with URL credentials, query strings, authorization headers and tokens removed. A check
or an index that works clears it. The repository response carries both, and `auto_check_hours` for the card. The reason for a failed index is `IndexRun.error`, attached
to the repository response as `last_error` (redacted, 300 characters) only while it is in the error state. The retention sweeper
(`_retention_sweeper`) is started from the same lifespan; it had been written but never started, so the daily clean-up only ever ran from its
manual endpoint.

## Watching RepoLens itself
`telemetry.py`. Besides HTTP request count and latency, `/metrics` (Prometheus text; bearer token when `REPOLENS_METRICS_TOKEN` is set) exposes:
`repolens_index_runs_total{status}`, `repolens_index_seconds` (histogram), `repolens_index_retries_total`, `repolens_answers_total{mode,cached}` and
`repolens_answer_seconds{mode}` (counted in `knowledge.ask`, so Ask, chat and full quality runs all show), `repolens_llm_tokens_total{kind}` (from
`usage.record_event`; local embeddings spend none), `repolens_quality_runs_total{trigger,status}`, `repolens_quality_pass_ratio{org}`,
`repolens_repositories{status}` (counted from the database when scraped, not kept up to date by writers), and per background loop
`repolens_job_last_success_timestamp_seconds{job}` and `repolens_job_failures_total{job}`.

Each loop started in `main.lifespan` registers itself (`register_job(name, every_s, first_s)`) and reports each pass (`job_ok` / `job_failed`).
`job_report()` classifies a loop as `ok`; `waiting` (still inside its first delay); `failing` (the last pass raised); or `late` (no pass in
two intervals plus a minute, or never ran past its first delay plus that). Registering up front is the point: the retention sweeper once
never started and nothing showed it, whereas now it would show as `late`. `GET /api/metrics/health` (admin) returns the loops, repository counts
by status, the last completed quality run and a list of plain-language problems; Insights shows it as "RepoLens health". A useful alert is
`time() - repolens_job_last_success_timestamp_seconds > 2 * <interval>`, or `increase(repolens_job_failures_total[1h]) > 0`.

## Systems: repositories analysed together
`services/groups.py`, `api/groups.py`, tables `repo_groups` and `group_overviews` (migration 0027), page `pages/Graph.tsx` with `SystemGraph.tsx`.
A group is a saved list of up to 15 repository ids with a name, a description and `created_by`; it is shared in the workspace. Nothing about the
picture is stored: `analyse(db, org, ids, days)` computes it when asked, from data that is already indexed.

* **Links.** `_links` joins `kg_edges` to `kg_nodes` twice (source and destination) and keeps the edges whose two ends are in different chosen
  repositories, except `CONTAINS`. They are aggregated per ordered pair (count, summed weight, count by relation) with the best `trust`
  (`graph_insights.trust`: fact, inferred or uncertain) and up to three example edges per pair, strongest first, each with its evidence string.
  Cross-repository edges are created by `graph.build_repo_graph` (a call to a name that exists in exactly one other repository, document mentions,
  semantic similarity), so a repository must be indexed after the others it uses for the arrow to appear; the daily re-index repairs that.
* **Strong, URL and name-only.** (The URL and import finders below now run as stored detectors, see "Stored dependencies between repositories".) A cross-repository edge below weight 0.8 is a call matched by name alone (`graph.build_repo_graph` adds one when
  a name exists in exactly one other repository); it is counted as `weak`, the pair's trust stays `uncertain`, and it is left out of the code graph
  unless `weak=true`. `_http_links` adds a third kind that is not stored in the graph: for every function, method or class chunk, quoted strings are
  searched for URL paths and compared with the route inventory (`routes.parse` of each repository's `routes` chunks) by full path and by tail, so a
  caller that leaves out a gateway prefix still matches. A route counts only with two fixed words of three or more letters (or one of eight), and files
  under docs, examples, tutorials, scripts or tests are skipped on both sides. The result is cached per set of repositories and index versions. The
  edge runs from the function holding the URL to the route's handler (`rel` `HTTP`, trust `inferred`, weight 0.7).
* **Imports.** `_import_links` is the strongest proof and is not stored in the graph either. `_packages` lists what each repository offers: the top
  directories of its Python packages (a directory with `__init__.py` whose parent has none, outside docs, examples and tests) and each `package.json`
  `name`. Every function, method and class chunk of the other repositories carries its file's import statements (`CodeChunk.imports`, kept on
  definitions only) and the names it calls (`calls`); `parse_imports` reads those and keeps the ones that name another repository's package. For
  `from userlib import get_user` the `_Resolver` looks for `get_user` defined in `userlib/__init__.py`, and when that file only re-exports it
  (`from .core import get_user as get_user`, read from the file's own text and import lines) follows the re-export up to three files deep to the
  definition (`fact`). A name the package takes from a third package (`from starlette.responses import Response`) is dropped, since it is not defined in
  the repository; one found only somewhere under the package directory is `inferred`. An edge runs from the function that calls the name to the
  definition (`rel` `USES`), or from the file when only the import exists (`IMPORTS`); `import userlib` then `userlib.get_user()` links through the call
  name and is `inferred`. At most four calling functions are drawn per definition and the rest are counted in the first edge's evidence. A proved edge
  replaces a name-matched `CALLS` edge between the same two nodes. In `_links` imports count in `imports` and make the pair `fact`.
* **Code graph.** `GET /api/groups/code-graph` returns what the knowledge-graph view draws (`node_dict`, `edge_dict`): the nodes at both ends of up
  to 60 cross-repository links (imports first, then HTTP, then calls the graph states), the file or class that contains each, and up to two callers or callees in the same
  repository, at most 150 nodes. `src` and `dst` narrow it to one direction of one pair. The page draws it with `ForceGraph`, which already puts
  each repository in its own area and bridges between them.
* **Change together.** `_coupling` reads commits in the window: a ticket key (`[A-Z][A-Z0-9]+-\d+`) in messages of two repositories is weighted three,
  the same author changing two repositories on one day is weighted one; bot authors (`ownership.BOT`) are skipped.
* **Heat.** `_risk` counts commits, changed lines, fix commits (the same words `/api/graph/heat` uses) and open drift alerts per repository;
  `_heat` scales each to 0..1 on a log scale across the chosen repositories.
* **Overview.** `facts()` renders the analysis as plain lines; `generate` shows the model only those lines (`SYSTEM` forbids other names), flags
  paths, routes and functions in the answer that are not in the facts (`unsupported`, a string comparison, no database), and stores the result in
  `group_overviews` with `created_by`, the model, and the repository ids it was built from. A failed model call raises 502 with the reason and
  stores nothing; with no model the facts are stored under a label saying so. The newest ten per system are kept.
* **Access.** A group's response lists only repositories in the caller's `Scope` and counts the rest; analysis runs on the visible ones only; an
  overview is returned only when `scope.can_all(overview.repo_ids)`, re-checked on every read like investigations. Unknown and invisible
  repository ids are the same 404. Writes go through `authorize` (`group.write`, `group.overview`, both member); changing or deleting a group needs
  its author or an admin. `purge_repository` calls `forget_repo`, which removes the repository from its groups (deleting a group left empty) and
  deletes overviews written from it. `POST /api/groups/{id}/overview` is in the heavy-call rate limit.

## Stored dependencies between repositories
**Drift quality** (`services/drift.py`): `detect` skips history pages (`HISTORY` pattern on the page path) and changed nodes whose name is not `specific` (an underscore, camelCase, a class-like capitalised name of five letters or more, or twelve letters or more; any part of a qualified name may qualify; files always do) or that live in test paths; each stored symbol carries `lines` changed. `prune` (run by `refresh` every time the list is read) deletes open alerts on history pages or with no specific symbol left and trims weak symbols from the rest. `GET /api/wiki/drift` adds `mention` (first line of the page that names the symbol, from `Document` or the page's code chunks) and `changes` (commits between the two revisions that touched the symbol's file, from `changes`) for the first 60 alerts and 6 symbols each. `POST /api/wiki/drift/dismiss-all` (`document.write`) dismisses up to 300 ids, skipping any the caller cannot see.

**Cross-repository links on the Knowledge graph** (`api/knowledge.py` `_repo_links`): the overview, when not limited to one repository, adds up to `LINKS_SHOWN` (80) stored links of kinds import, http, manifest and shared names (never uncertain ones), between repositories the reader may open, as edges with provenance `repo_link`, and adds their end nodes if the ranking did not pick them. `graph_insights.trust` treats `static_analysis` edges as fact only from weight 0.8, inferred from 0.5.

**Name-only calls across repositories** (`services/graph.py`): when a function calls a name that exists exactly once in another repository, the index adds a weak `CALLS` edge (weight 0.4, never drawn unless asked for). `method_calls_only` skips it when every call of that name in the function is on an object (`conn.execute(...)`, `obj->run()`, `Type::make()`): the receiver is something else, so a function of the same name elsewhere is a coincidence. A plain call (`execute(job)`) still links, and a real dependency is proved by an import, URL or manifest, which are separate links. Existing repositories drop the old edges when they are indexed again.

**Sign in with GitHub** (`services/github_login.py`, `api/github_login.py`, table `github_login_configs`, migration 0034): the OAuth app is the server's (`github_login_client_id` and `_secret` settings), and `available` is true as soon as both are set. `begin` stores state and a PKCE verifier in `sso_flows` (with `org_id = "github"`, since the workspace is not known until GitHub answers) and redirects to `github.com/login/oauth/authorize` with the `user:email` scope. `complete` exchanges the code (fixed GitHub hosts, no configurable URL), reads `/user` and `/user/emails`, keeps verified addresses only (primary first), and then `_existing` signs in the account one of them belongs to (refusing a deactivated account, one linked to a different identity, or one whose workspace has turned GitHub off) and links it by `external_id = github:<id>`. Only when no account matches does `_create` run, and only for a workspace whose `allowed_domains` contain one of the addresses (row `auto_provision` is true exactly when domains are listed; role viewer or member, `auth_source = github`); otherwise the person is told to ask for an invitation. The access token is not stored. The one-time code and `/api/auth/sso/exchange` are shared with OpenID Connect. Admin routes `/api/settings/github-login` use the `sso.configure` action; a domain already used by another workspace's GitHub or OIDC settings is a 409.

**Drafts and reviews are swept** by `retention.sweep` after `REPOLENS_RETENTION_DRAFTS_DAYS` (180; 0 keeps them): both `feature_drafts` and `persona_runs`, shared or not.

**Languages read for imports** (`services/lang_imports.py`): Ruby (`require`; gems from `.gemspec`), PHP (`use`, groups expanded; classes from `namespace` plus the declared type), Swift (`import`; modules from `Package.swift` targets and `Sources/<Module>/`) and Scala (`import`, groups and wildcards; names from `package` plus declared classes, objects and traits, sharing the JVM table with Java and Kotlin). `parsing.LANG_BY_EXT` now indexes `.php .swift .scala .cc .cxx .hpp .hh .lua .ex .exs .dart` as text. `repo_links.joined_urls` reads URLs added together from pieces (the variable parts become `{}`), and the pieces of such a URL are not matched on their own, so `"/items/" + id + "/reserve"` reaches the reserve route, not the list route. A URL written in a docstring or a comment is not a call: `repo_links.without_prose` takes docstrings and comments out of a function before its URLs are read. `DETECTION_VERSION` is `d8`.

**Personas** (`services/personas.py`, `api/personas.py`, table `persona_runs`, migration 0032): `PERSONAS` holds each specialist's system prompt (a shared JSON schema plus a stance); adding one is adding an entry. A persona with `uses_dependencies` (the architect) also gets `features.dependency_facts` in its prompt, stored in `notes.dependencies` and filtered by the reader's scope on every read. `POST /api/personas/runs` (policy `persona.run`, member) reuses `features.gather` and `features._shown` for the code, makes one `persona-reviewer` model call (tier strong, workflow `persona-review`), then `verify`: a finding stays only if its file was shown and its quoted evidence is found in the file (whitespace-insensitive; the line is recomputed from the quote). Suggested Python is parsed (`code_ok`), never run. The row is created first so the ledger (`features.ledger(..., workflow)`) ties calls to it; failures store their reason. Reuse is by the author's own finished run of the same persona, repository and indexed commit with at least 60% content-word overlap (`fresh` skips it). Privacy is the same as drafts (`shared`, author-only changes); `forget_repo` deletes runs. **Overview mode** (`mode=design`, any persona with an `Overview`; the key stays `design`): same route and table, no migration. Each persona's `Overview` (label, button, the titles of its two documents, and what to say in each section) is turned into the instruction by `overview_system`, which asks for plain text in fixed `=== SECTION ===` headings (summary, hld, lld, diagram, components, flows, not covered), not JSON, because long markdown inside JSON strings kept breaking; `parse_design` reads it, and a missing or odd section is empty, never an error. The run's `notes.mode` is `design` and the result is `notes.design` (`hld`, `lld`, `diagram`, `components`, `flows`, `not_covered`) with `findings` empty. The prompt is the matched files (at most 4) plus `overview_files` (entry-point names first, then `KGNode.degree`, excluding `_NOT_CODE`; at most 7), the latter shown by `outline` (a short file whole, a long one as its head and declarations), plus the repository layout and the dependency facts (architect only). `verify_design` keeps a component or flow only if it names a shown file, checks the Mermaid with `_diagram` (a flowchart or graph; no click, link or href directives, init blocks or markup other than a line break; the reason is stored when it is left out), drops a language label the model put on a line of its own, and redacts text. Reuse (`earlier`) compares `notes.mode`, so a review is never returned for an overview. When any review's request matches no code, `overview_files` is used (5 files) and `notes.main_files` lists them.

**Feature drafts** (`services/features.py`, `api/features.py`, table `feature_drafts`, migration 0030): `POST /api/features` (policy `feature.draft`, member) retrieves code for the request in the chosen repository (`knowledge.retrieve`, scope applied), reads up to five files at the indexed commit (`fixes._read`), and asks one model call (`feature-writer`, tier strong, workflow `feature-draft`) for JSON: spec, edits, new files, tests and PR text. Edits go through `fixes.apply_edits` (exact, once, no forbidden paths); new files may not exist already or use forbidden paths. `review` is static (`ast` for Python; no execution). `impact_of` calls `repo_links.impact` for each touched file. `draft` first looks for the author's own finished draft for the same repository and indexed commit whose request shares at least 60% of its content words (`answer_memory._words`, no embedding call) and returns it with `reused: true`; `fresh: true` skips that. `apply_edits` (features) wraps exact-once replacement with `locate`: line numbers, trailing spaces and indentation are forgiven only when exactly one place matches; on a miss `_repair` asks the model once, showing only the files the edits name. `gather` returns the matching line spans and `_shown` prints a long file only around them. Other repositories: `dependency_facts` reads the stored links (`lk.rows`, kinds import, http, manifest; trust not uncertain) whose far end is a file the request retrieved, split by the reader's `Scope` (facts about repositories they cannot open are only counted); `related_code` shows up to `RELATED_FILES` (2) files of each of up to `RELATED_MAX` (4) chosen repositories as excerpts, linked files first, then retrieval; `context_prompt` adds both as the DEPENDENCIES and OTHER REPOSITORIES sections. Only files of the chosen repository are in `texts`, so `apply_edits` refuses an edit to anything else. The row stores `related_ids` and `context` (migration 0033; the API re-filters both by the reader's scope on every read), `earlier` requires the same related set, and `review` appends the outside dependants from `impact_of` to signature and removal warnings. `ledger` sums `llm_call_events` for the draft id, so a failed draft keeps its cost. The row is created before the model call and marked `failed` with the reason if the call or the application of the edits fails. Drafts are private to their author (admins included) unless `shared`; a shared draft is readable by anyone whose scope covers its repository. `PATCH /api/features/{id}` sets `shared` (author only, migration 0031); `DELETE` is the author, or an admin for a shared draft. `forget_repo` deletes them.

**Architecture** (`services/architecture.py`, table `arch_rules`, migration 0029): a rule is `forbid` from one repository to another, kept per saved system (cascade on delete; removing a repository removes its rules). `GET /api/groups/{gid}/architecture` runs `analyse` over the repositories the reader may open and returns each rule with `broken` and the proving examples, the count of rules hidden by scope, and `cycles` (strongly connected parts of the graph of pairs with at least one code dependency: `strong + http + imports + declared`; deployment and shared-name links, and weak matches, do not count). Rules still use every proven link, `infra` included. `POST /{gid}/rules` and `DELETE /{gid}/rules/{rid}` are `group.write` and need an admin or the system's author; notes pass through `redact_stored`. `GET /api/groups/export?format=mermaid|json` renders the same proven pairs (labels have bracket, quote and newline characters removed so a name cannot break out of the diagram). `code_graph` adds `heat` (0..1 per node, log scale of commits in 90 days touching the node's file) and `heat_days`.

`services/repo_links.py`, tables `repo_links` and `link_states` (migration 0028). The finders that used to run each time the Graph page was opened now live here
as **detectors** (`Detector`: `name`, `kind`, `languages`, `detect(db, ids) -> (links, coverage info)`), registered in `DETECTORS`. Today there are two,
`ImportDetector` (imports, resolved to definitions through a package's re-exports) and `HttpDetector` (URLs matched to routes); a new kind of link is a new
detector, with nothing else to change. `refresh(db, org)` runs them over every repository of the workspace when the fingerprint (each repository's
`indexed_sha`) differs from `link_states.fingerprint`, under one lock per workspace, and then stores the result: a link seen before keeps its `first_seen_at`,
one that is no longer found gets `gone_at` (kept 180 days as "removed"), a link that comes back counts as new again. A detector that raises is logged and its
kind is left alone, so one broken finder never makes the others' links look removed. `link_states.baseline_at` is set when a workspace is first looked at;
links that existed then are never reported as new. `after_index` (called from `_run_index`, debounced per workspace by `auto_link_delay_s`) refreshes after an
index, so a new dependency is noticed with nobody watching; the page also refreshes lazily when the fingerprint is stale. Settings: `auto_link_refresh`,
`auto_link_delay_s`. `DETECTION_VERSION` is part of the fingerprint: change it whenever a detector finds links differently, and every workspace works its links out again. Metrics: `repolens_repo_links{kind}` and `repolens_repo_links_new_total`.

* **Asking about a system** (`groups.ask`, `POST /api/groups/ask`). It calls the ordinary `knowledge.ask` with the chosen repository ids (so retrieval is limited
  to them and to the caller's `Scope`) and three extra parameters: `extra`, `memory_tag` and `addon`. `extra` are pseudo-results of kind `analysis` built by
  `system_facts` (the fit-together overview, the stored proof lines ranked by overlap with the question's key words or limited to one pair, the impact of one
  node, and the coupling), appended after the retrieved ones so they are numbered, cited and name-checked like any other source; `context.blocks` keeps
  them whole instead of condensing them to the query terms. `memory_tag` is the link-state fingerprint plus the focus, so a saved answer is never reused
  after the dependencies change. `addon` tells the model what the analysis sources are and not to claim a dependency no source states.
  `retrieval_focus` limits retrieval to code and pull requests (documents too when the question names them) and passes `skip_paths` so a locale folder
  under a docs directory is dropped, unless the question is not ASCII. The action
  `group.ask` is open to viewers and rate limited with the other model-backed calls.
* **Manifests** (`services/manifests.py`, `ManifestDetector`). Pure parsers, one per file type, each returning what the file provides and what it requires with the line of
  each (`provides`, `requires`, `error`). `tomllib` reads TOML and `json` reads JSON; XML (`pom.xml`, `.csproj`) is read with patterns, never an XML library, because
  entity expansion in a hostile file could exhaust memory (a test feeds it an entity bomb). A file that cannot be read gives an error in the coverage, never an
  exception. `_manifest_texts` rebuilds each manifest from its chunks line by line (skipping tests, examples and vendored folders). Names are compared after
  `manifests.norm` (for Python `User_Lib`, `user-lib` and `user.lib` are one package). A requirement that names a package another repository provides becomes a
  `repo_links` row (`kind` `manifest`, `rel` `DECLARES`, `tier` `declared`, trust `fact`) between the two manifest files, with several requirements from one file to one
  file counted in `more`. `analyse` compares declarations with use: `declared_unused` (declared, no import, URL or stated call) and `undeclared` (used, not declared, and
  only when the first repository has a manifest we read and the second offers a package). `surface` lists who declares a repository's package (`declared_by`) and no
  longer counts a manifest file as a class or function. The indexer now keeps `go.mod`, `Gemfile`, `.csproj`, `.kts` and `.gemspec` (`parsing.SPECIAL_FILES`,
  `LANG_BY_EXT`); an existing index gains them on its next index.
* **Shared names** (`services/identifiers.py`, `IdentifierDetector`). `identifiers.extract(path, text)` reads one file by its kind (`classify`: Dockerfile, CI,
  Compose, YAML for Kubernetes/Helm/Argo, Terraform, shell, `.gitmodules`, example env files, other config) and returns `Ident`s (`kind`, normalised `value`,
  `role` defines or refers, `line`). Everything is line and pattern based, never a YAML library (an anchor bomb would expand), and only names are kept, never an
  environment variable's value or a URL's credentials. `norm_repo` makes every spelling of a repository address one `host/owner/name`, `norm_image` drops tag,
  digest and registry alias and refuses base images and templates, `host_of` refuses `localhost` and the git hosts. The detector reads config and text chunks of
  each repository, adds each repository's own address (`url`, `web_url`) as a definition, and reads application code (function, method and class chunks) with
  `code_refs` only for names some repository defines (environment-variable reads, URLs to defined hosts, string literals equal to a defined queue or topic).
  `_join` links a reference in one repository to a definition in another (never the same one), skips a name defined by more than `MAX_SHARED_DEFINERS` (3)
  repositories, keeps `MAX_PAIRS_PER_KIND` (6) file pairs per pair of repositories and kind and counts the rest in `more`, and writes one `repo_links` row per file pair with
  `kind` set to the kind of name (`repo_ref`, `image`, `host`, `queue`, `env`; `Detector.kinds` lists several so a failure leaves all of them alone). `IDENT_MAP`
  gives each kind its trust and its relation: `REFERENCES` and `DEPLOYS` are fact, `CONNECTS` and `USES_QUEUE` inferred, `CONFIGURED` uncertain (counted as weak, drawn
  only with name matches). A link to a whole repository ends at an anchor file (README, manifest, else its first file). Evidence passes through `redact_stored`.
  `_coverage` adds each repository's `role` (`infrastructure` when five or more of its non-test files are pipelines, manifests, Terraform or scripts and at least
  twice the code files). `surface` lists who points at a repository by name (`linked_by`).
* **Imports in other languages** (`services/lang_imports.py`): `ImportDetector` also calls `lang_imports.scan`. It reads each Go, Java, Kotlin, C#, Rust, C and C++ file's import lines from its chunks
  (`CodeChunk.imports` plus the text, because the parser keeps definitions only for Go and Java), works out what each repository offers (`go.mod` module, `Cargo.toml` crate, JVM class by `package`
  line or by path, C# namespace and declared types, header files by basename) and links file to symbol (`IMPORTS`, trust `fact`) or file to file. A name that could be in several other repositories,
  a header matched by basename only, or a JVM package guessed from the path is `inferred` (weight 0.7). A repository that has the name itself never links. `DETECTION_VERSION` is `d5`.
* **Coverage.** Each detector says which languages it reads (`languages`); `link_states.coverage` records, per repository, the languages found (function, method
  and class chunks), the ones a detector cannot read (`unread`), the packages it provides and its route files. The Graph page prints "Not read: go in
  orders-svc" so an empty graph is not mistaken for "no dependencies".
* **Blast radius** (`impact`): the stored links whose destination is the node (or, for a file, anything defined in it), limited to repositories in the
  caller's `Scope` (the rest are only counted), the top two recent authors of each calling file (`Change.files`, bots skipped), and in-repository callers one step
  further in (`CALLS` edges with weight 0.5 or more, three per function).
* **Public surface** (`surface`): links grouped by destination, with the number of uses (links plus `more`), and, for Python packages, the names the package
  `__init__.py` re-exports or lists in `__all__` that no stored link points at. A name unused here may be used outside the workspace, and the page says so.
* **What changed** (`changes`): new links (`first_seen_at` in the window and after `baseline_at`) and removed ones (`gone_at` in the window), grouped by
  repository pair with up to three examples and their proof lines.

## Graph insights
**Worlds.** `ForceGraph.layout` groups nodes by repository (`repoGroups`). With two or more, `placeWorlds` puts the repositories on a wide ring and
relaxes their centres: they never overlap, and repositories with links between them are pulled to just beyond touching, in proportion to the number
of links. Each node is pulled to its own repository's centre, and a link across repositories is a longer, weaker spring. The drawing adds a faint
region and name per repository and draws cross-repository links as amber dashed bridges. One repository uses the original single-cluster layout. Which nodes reach the browser is decided by `GET /api/graph/overview`: for one repository its `limit`
most-connected nodes; for all of them a budget of `limit` per repository (at most 400) shared out with a window function (`row_number() over (partition by
repo_id order by degree desc)`), every repository getting `budget / repositories` of it and the most-connected of the rest filling any room a small one leaves.

`services/graph_insights.py` derives three things from the stored graph, with no model call. **Trust** maps each edge's provenance to fact
(static analysis, document link, git, GitHub), inferred (semantic, document mention) or uncertain (the same with weight under 0.5);
`edge_dict` carries it. **Communities** come from deterministic label propagation over one repository's edges (nodes visited in sorted order,
ties to the smaller label, groups under three left out, numbered by size), labelled by their most common directory. **Hubs** are the highest-degree
code and document nodes; **surprising connections** are the rarest links between two communities (never CONTAINS or MODIFIES). The result is
cached per repository until it is indexed again and rendered as the Start here report (`GET /api/graph/report`, `/api/graph/communities`, and a
`community` field on node dicts). The MCP server exposes `graph_overview`, `graph_neighbors` and `graph_path`.

## Automations

`services/automations.py`, `api/automations.py`, tables `agent_rules` (an admin's switch: event, repository or all, daily limit, every branch, and the admin it runs as) and `agent_runs` (one row each time a rule fired or was skipped; unique on workspace, event and event key, which is what stops a retried delivery being handled twice). `api/webhooks.py` passes a verified `workflow_run` event to `automations.on_workflow_run`, which only decides and records; `work` runs on a small thread pool (inline in tests), reads the failed jobs through `GitHubClient.failed_jobs` and `job_log`, parses them with `ci_logs`, and calls the normal `create_investigation` and `submit`. The investigation carries `source = "ci_auto"` (migration 0035). It runs as the rule's admin through the same access scope as any investigation, and the policy gateway has `automation.read` and `automation.configure`, both admin. Nothing in this path writes to GitHub, except `post_draft` after an admin's approval (below).

A second event, `pr_review`, uses the same tables (`agent_rules.event`, `agent_runs.event`; migration 0036 adds `agent_runs.detail`). `automations.on_pull_request` handles an `opened`, `reopened` or `ready_for_review` pull request request that is not a draft (the key is the number and the head commit, so a retry is not reviewed twice); `work_pr` fetches the pull request, its files and each changed file at the head commit (`GitHubClient.get_pull`, `pull_files`, `file_text`), and calls `personas.run(..., material=(texts, spans))`, the one change to the persona service: the caller gives the text and the changed line ranges (`automations.hunks` reads them from the diff) instead of the index being searched. The daily limit counts started pull request runs; for CI failures it counts investigations. Each reviewed pull request and each CI failure also writes an `agent_drafts` row (migration 0037, with `agent_rules.re_review`): the inbox. `compose_review_comment` builds the Markdown from the persona runs and the run's `detail`: `detail.reviews` (failed reviewers too) and `detail.unread`, the unread changed files counted by reason from the whole list (`detail.skipped` keeps only twenty names; `pull.changed_files` shows how many `pull_files`, one page of at most 100, did not list). A failed reviewer's stored error is turned into one of a few fixed phrases (`failure_reason`) so provider text never reaches the public comment, and `review_status` writes the run's line from the same facts. `personas.run` reads the model's reply apart from the call, so a parser message never goes through `describe_failure`. `post_draft` is the one function that writes to GitHub (`GitHubClient.comment_pull`) and runs only from `POST /api/automations/inbox/{id}/approve` (policy action `automation.post`, admin), appending a footer, recording the audit event `automation.comment_posted` and keeping the draft with the reason when GitHub refuses. `retry_run` re-runs a record (`automation.run`, admin) and dismisses the earlier try's drafts, and a persona whose model answered with something unusable is tried once more. A `synchronize` event is reviewed only when the rule's `re_review` is on, at most `MAX_REVIEWS_PER_PR` times. `personas.name_findings` gives each kept finding an `id` (`finding_id`: a hash of persona, file and the whitespace-squashed evidence; a repeat gets `-2`). `draft_review` stores `meta.findings` (id to persona, title, file, severity) on the draft, finds the newest earlier review draft of the same pull request at another commit (`previous_review`), and passes it to `compose_review_comment`, which lists new findings in full, the rest by title and the gone ones as fixed only when that persona finished and the file was read again or removed; `meta.since` and `meta.changes` record the comparison. `describe_runs` reads which model wrote what from `llm_call_events` (by workflow id) and `PersonaRun.model`, so the Agent page shows what happened, not what was configured.

## Risk of each agent action
`services/action_risk.py`. `policy.AGENT_ACTIONS` lists each action with `writes`, `reach` (0 to 1) and `undo` (0 to 1); `assess(action, files, text, public=, dependents=)` returns an `Assessment` (`decision` allow, approve or block; `score`; the three factors; `needs` member or admin; up to five `reasons`). Sensitivity is the worst file (`file_sensitivity`: `SECRET_FILE` 1.0 unless an example, `AGENT_SETUP` and `PIPELINE` 0.9, then `risk.SENSITIVE_HIGH` 0.8 and `SENSITIVE_MED` 0.5, docs and tests 0.1), or 1.0 when `redact_stored` finds a secret in the text. Blast radius starts at `reach` and grows with files, dependents (from `risk._graph_context`), a public repository and more than three mentions. Score = 100 x (0.45 s + 0.30 b + 0.25 u); block at 85, approve at 40 or when `reach` is 0.5 or more, admin at 60 or sensitivity 0.9. It is wired in four places: `explorer.explore` skips a blocked `code.open` and tells the model; `automations.draft_risk` scores an inbox draft on the text that would be posted, shown in the inbox view, traced on the review run (`agent_controls.note_risk`) and checked again in `post_draft`; `fixes.pull_request_risk` scores a fix's files and added lines, stored in `checks.risk` when drafted and rescored with the repository's visibility when decided; `policy.authorize_agent_action` raises 403 for a block or a missing admin and audits `agent.<action>` with the score.

## More triggers, controls and health for the agent

`services/merge_watch.py` reviews merged pull requests without a webhook: the `merge-check` loop in `main.py` lists the recently closed pull requests of each repository whose pull request rule has `on_merge` (migration 0043) and hands each new merge to `automations.start_merged_review`, which shares `_start_review` (limits, run record, background work) with the webhook path. The run's key is `<number>-merged-<repository id>`, unique per workspace, so a merge is handled once even with two processes. `on_merge_since` is set when the rule starts watching, and nothing older than it, or than seven days, is reviewed. What the last look could not read is held in memory for the Agent page.

`services/agent_controls.py` holds the pause and the daily token budget (`agent_settings`, migration 0039), `gate` (checked before a run is made, recorded as a skipped run when it blocks), `tokens_used` (sums `llm_call_events` of the workflow ids a run recorded: its investigations, its persona reviews and `detail.workflow_ids`), `trace` (one line in `agent_runs.detail.trace`; `_finish` keeps the trace, the attempt count and the pull request numbers), `cancel` and `cancelled` (workers call it between steps; it commits first so what a worker noted is kept), `transient` and `next_delay` (a `GitHubError` with no status, 429 or 5xx is retried; `automations._again` reruns the same worker after the delay, on a daemon timer, or at once in tests), `reap_stuck` (also run by the investigation reaper loop) and `health` (merged into `/api/metrics/health`). `services/agent_triggers.py` has the other events: `after_index` (called by `api/repos.py` when an index completes) drafts `proposals.draft_update` for open drift alerts under the rule's admin; `on_investigation_done` (called by `investigations.run_investigation`) fills a pending pull request comment; `nightly` (the `agent-watch` loop in `main.py`, registered as a background job for the health page) writes the stale pages list. The events are `ci_failure`, `pr_review`, `drift_draft` and `watch`, each with its own rules in `agent_rules`.

A `Persona` can carry `always`, a pattern for files it reads whatever the request names (`MANIFESTS` for the dependency reviewer, `DOC_FILES` for the documentation checker). `personas.always_files` picks them from the indexed paths (shallowest first, test and sample directories left out, at most `STANDING_FILES`) and reads them at the indexed commit; `run` shows them as outlines and records them in `notes.standing_files`. A pull request review, which passes its own `material`, never adds them.

`api/webhooks.py` verifies the signature, then `handle` acts on the event and records it with `services/webhook_log.py` (`webhook_deliveries`, migration 0040; one row for each workspace that has the repository, one without a workspace for a refused or unmatched delivery). It also answers GitHub's `ping`. `services/agent_commands.py` handles `issue_comment`: `parse` reads `/repolens review|ask` from the first line, `on_issue_comment` checks `author_association` and the sender type, applies the pull request rule, the gate and the daily limit, and starts `automations.work_pr` (event key `<number>-c<comment id>`, so `reviews_of` counts it) or `work_ask` (event key `ask-<number>-<comment id>`, the question kept in `detail.question`, which `retry_run` reads to answer again). `work_ask` calls `knowledge.ask` as the rule's admin with that admin's scope and leaves the answer as a `pr_comment` draft. `GET /api/automations/webhook` and `POST /api/automations/webhook/test` (admin) feed the **GitHub connection** card.

## The explorer

`services/explorer.py` and an optional `explore` node in `agents/workflow.py`, between `gather` and `rank`, added to the graph only when the workspace has `llm_settings.explorer` on (migration 0038) and a model is connected. `explorer.parse_action` accepts exactly three tools and `done` with validated arguments (a path must be relative with no `..` and no drive letter; a symbol is an identifier), `explorer.explore` loops at most `MAX_STEPS` times within `MAX_ADDED` chunks and `BUDGET_S` seconds and stops after `MAX_BAD_REPLIES` invalid replies or a model error. The tools reuse `retrieval.search_chunks`, a `CodeChunk` query limited to the investigation's repositories, and `retrieval.find_callers`; the chunks they add are dicts like the gather node's, with a low score and `explored` naming the tool. The task kind `explorer` starts on the light tier. The steps are stored in `investigation.evidence["explorer"]`. `LLMClient.complete` also asks again with a larger budget (up to `RETRY_TOKENS`) when a reply came back empty because the budget ran out, which is what a model that thinks before answering does.

## Real-bug evaluation, calibration and injection tests
`agents/workflow.py` ranks suspects with one entry per file, down-weights commits that share no words with the report and context files (docs, tests, changelogs) unless a stack trace names them. `evals/suites/bugs.py` mines fix commits from a local repository, snapshots the repository at each parent commit (a shared clone whose
only reachable history ends there), indexes it with the offline stack and scores retrieval and the investigation shortlist against the
files the fix changed, with Wilson intervals and a random-ranking comparison. `services/calibration.py` compares investigation
confidence with confirmed/rejected reviews (bands, Brier, ECE, pool-adjacent-violators curve once 20 reviews exist) behind
`GET /api/dashboard/calibration`. `tests/test_injection.py` is a red-team suite: hostile text in documents and code must stay on the
data side of every prompt, planted secrets must not reach a prompt, a model that obeyed the attacker cannot edit build or deploy files,
add command execution or network calls to a fix, or flood a report, and the frontend has a guard test against raw-HTML rendering.
`services/hidden_text.py` replaces hidden content with visible markers before it is stored or sent: invisible and bidirectional-control characters, Unicode tag characters, and comments, invisible elements and base64 that read like instructions to an AI tool (`neutralise`, `for_storage`). `LLMClient.complete` runs it on every prompt before secret masking; the indexer, the document connectors, the wiki importer and the pull request reader run it on what they keep. A prompt joins passages from many files, so a comment or hidden element that spans blank lines loses only the paragraphs that read like instructions, and an unclosed `<!--` reaches no further than its own paragraph; in a stored document (`one_document`) it reaches the end.

## Evaluation suites, feedback and server metrics
`repolens/evals/suites/` scores the daily-use paths against fixed data: `docs` indexes a 24-page corpus into a throwaway database
and measures retrieval by question style, `memory` scores the two matching signals of the answer memory on labelled pairs and
sweeps thresholds, `routing` replays task shapes through `decide()` against three priced virtual models. Embedders are
pluggable (`--embedder http` for any OpenAI-compatible endpoint). `evals/baselines/suites.json` is the contract the CI gate enforces.
`feedback_events` stores thumbs up/down with the (redacted) question and a few flags; `GET /api/feedback/summary` feeds Insights.
`services/embedding_state.py` records the embedding model per workspace after the first index and compares it with the
configuration. `services/sysmetrics.py` samples /proc every five seconds (CPU, memory, network) and the request guard records
request rate and latency into the same ring buffer for `GET /api/metrics/system`.

`services/outbound.py` builds the "what leaves this server" list from the stored connections and the server settings; it never reads
a secret and a destination on localhost is reported as staying on the machine.

## Browser tests
`frontend/e2e` (Playwright) starts `uvicorn` on a throwaway SQLite database (port 18000) and the Vite server proxying to it (port
15173), registers a workspace through the API and drives the UI in a real browser. They guard what unit tests cannot: that a page
renders with the real API's answers. Run with `make e2e`; CI runs them in a separate job.

## Not implemented
Fix generation / Blue-Red-Judge agents and a generated-code execution sandbox, a GitHub App installation flow (the webhook
receiver for `push` re-indexing is implemented), multi-factor authentication.

## Measured limits (single PostgreSQL 16 + pgvector 0.8, 256-dimension vectors, 200,000 chunks, one 8-core machine)
Vector table 261 MB plus HNSW index 260 MB plus full-text index 39 MB. Nearest-neighbour search: 4.6 ms unfiltered, about 40 ms
when filtered by workspace and repository (the planner scans exactly, recall 100%), full-text OR query about 120 ms. Building the
HNSW index took 7.7 minutes single-threaded (parallel build needs more shared memory than a default container has), so for a very
large first import load the rows first and build the index afterwards. The local hash embedder produces about 5,700 chunks per
second (a million chunks in under four minutes); a model behind an HTTP API is limited by that API. SQLite (development) reads
every chunk into Python, so use PostgreSQL beyond a few tens of thousands of chunks.

## Scaling notes
Background work (indexing, pull request and wiki syncs, investigations, automatic agent runs) is kept in the `jobs` table
(`services/job_queue.py`, migration 0045), not in thread pools. Each API process starts worker threads (4 for
investigations, 2 for indexing and syncs, 2 for agent runs, the sizes of the old pools) that take one row at a time: on
PostgreSQL with `SELECT ... FOR UPDATE SKIP LOCKED`, and on any database with a compare-and-set update, so two workers or
two replicas never run the same job. A worker renews the lease of its running jobs (`REPOLENS_JOB_LEASE_SECONDS`, 300);
when a worker dies, its jobs are taken again once the lease runs out, if the task is safe to run twice (indexing, syncs,
investigations, which start again from scratch). Agent runs that may already have written to GitHub are not run twice:
the job is marked failed and the run is marked stopped by the usual sweep. A job given up three times stays failed, and
failed jobs are dropped after a week. Retries after a wait (an index or a GitHub call) are jobs with a later `run_after`.
Set `REPOLENS_JOB_WORKERS=false` on a process that should only serve requests. Tests run the work inline
(`REPOLENS_RUN_JOBS_INLINE`). For multiple API replicas, also put a gateway rate limit in front of sign-in and use RWX
storage for clones (an index job may run on any replica). Move the answer memory to a shared cache only if several
servers need one very hot cache; its lookup functions are isolated in `services/answer_memory.py`.
