# Security

Report vulnerabilities privately to the maintainers; do not open public issues for them. Use GitHub's private reporting (the repository's Security tab, **Report a vulnerability**; the maintainer must have it switched on), or contact the maintainer through their GitHub profile. The same guidance is on the app's public **Security** page (`/security`, readable without signing in, linked from the sign-in screen).

Controls implemented (see `docs/architecture.md` for the threat model summary):

- JWT auth with bcrypt password hashing; roles `admin | member | viewer` re-read from the database on every request.
- Every query is scoped by `org_id`; cross-tenant lookups return 404.
- Repository-level access (`services/access.py`): a `restricted` repository is visible only to admins and granted users. The
  same `Scope` object filters repository lists, search, Ask, the knowledge graph (nodes, edges, paths), investigations,
  incident memory, risk assessments and dashboard counts; hidden items answer 404, never 403. Background jobs run with
  their creator's scope, re-evaluated at run time.
- Dependencies (Graph page): links between repositories are stored per workspace but read through the same `Scope`: blast radius, public surface and what-changed count a repository you cannot open and never name it, and an unknown or invisible node answers 404.
- Systems (Graph page): a saved set of repositories is shared with the workspace, but a repository you cannot see is only counted in
  it, never named, and is left out of its analysis. A written overview is stored with the ids of the repositories it was built from and
  is returned only to someone whose scope covers all of them, checked on every read. Changing or deleting a system needs its author or
  an admin; writing an overview is a member action and rate limited with the other model-backed calls. The model sees only computed facts
  about the chosen repositories, treated as data, and names in its answer that are not in those facts are flagged.
- Stored text is scrubbed of high-confidence secrets (`redact_stored`) at ingestion; real `.env`/key/certificate files are
  never indexed. Repository URLs may not embed credentials; private clones use the connected GitHub token via an
  environment-passed header and only for its own host.
- Policy gateway (`services/policy.py`): deny-by-default, role check, per-action policy, audit event for every decision
  (including denials). Jira publishing additionally needs explicit approval, `allow_publish`, a completed investigation
  and passing citation verification.
- Jira tokens are Fernet-encrypted at rest and never returned by the API; the Jira URL must be https and not a
  private address outside `dev` (SSRF guard).
- Language model address: like the Jira URL, https and no private address outside `dev`, with one exception only the server's operator can make: `REPOLENS_LOCAL_MODEL_HOSTS` lists exact `host:port` pairs of local model servers (link local addresses such as cloud metadata services are never allowed through it). A workspace admin cannot add to the list. A keyless request carries no `Authorization` header. In `dev` any address is accepted, so do not run a shared server in `dev`. An `http` connection to a model on another machine sends prompts unencrypted. The compose files map `host.docker.internal` so the API container can reach services on the host.
- A saved language model key stays with its server (scheme, host and port): changing the address or provider in Settings, or testing another address, does not reuse it, and a new key must be pasted. The server's `REPOLENS_LLM_API_KEY` goes only to the server of the configured provider and address (with no provider configured: to a provider's official address, or to `REPOLENS_LLM_BASE_URL` if that is set). Gemini and GitHub Models have fixed addresses; only the server's operator can set another one for GitHub Models, and the connected GitHub account's token goes only to GitHub.
- Search model chosen in the app: it receives every indexed chunk, commit message and search, so only an address on this machine or a private network is accepted (with the production allow list, checked again at each use), no key is sent, only an admin can set it, it is audited, and only on a server with one workspace, because the choice affects everyone's search. **What leaves this server** shows it. A comparison sends one repository's code to the model server and is admin only; a server embedding key reaches the evaluation process through its environment, never its command line. As with language models, `dev` mode accepts any private address.
- Confluence: API token / PAT Fernet-encrypted, never returned; base URL goes through the same SSRF guard; imported pages are redacted for secrets before indexing, default to `restricted` visibility, and only admins can connect or import. Web-URL import accepts public https hosts only (redirects re-checked, 1 MB cap). Wiki Markdown strips `javascript:`/`data:` links.
- Single sign-on (OIDC, authorization code + PKCE): server-side single-use state/nonce/verifier, signature and claim verification with an algorithm allow-list, verified e-mail and domain allow-list, no cross-organisation linking, no admin from SSO, one-time exchange code instead of tokens in URLs. SCIM tokens are stored as hashes; deactivated users lose access immediately.
- GitHub OAuth device flow: device codes never leave the server, flows are bound to the admin and organisation that
  started them and expire; tokens are encrypted at rest and never returned.
- Secrets are redacted from text before it reaches an LLM prompt.
- The file viewer only serves paths present in the index (no path traversal); `git` runs read-only with a scrubbed env.
- Retrieved code and Jira text are treated as untrusted: the synthesis prompt instructs the model to ignore embedded
  instructions, and ranking/citation checks are deterministic, not LLM-driven.
- Containers run as non-root with read-only root FS (k8s), dropped capabilities and default-deny NetworkPolicies.

- Sessions: every sign-in is a server-side session carried in the token. People can list and end their sessions, sign-out
  ends the session on the server, a password change ends all other sessions, and a session unused for 8 hours
  (`REPOLENS_SESSION_IDLE_MINUTES`) ends by itself.
- Sign-in rate limiting: five wrong passwords for one account from one address pause sign-in for ten minutes
  (`REPOLENS_LOGIN_MAX_FAILURES`, `REPOLENS_LOGIN_WINDOW_SECONDS`); responses do not reveal whether the account exists.
- Model provider keys (Anthropic, Gemini, OpenAI-compatible), Bitbucket, Jira, Confluence and other connector credentials
  are Fernet-encrypted at rest and never returned; provider error text is scrubbed of the key before it reaches the browser.
  Adding a model requires a live test with the key on the server.
- Answer memory is keyed by the repositories the asker can see and is retired when the indexed sources change, so a remembered
  answer is never served to someone with less access. Browsing it shows members only answers made for their own scope; exported
  skills are redacted for secrets.
- Investigations have a time limit and a sweep that fails stuck runs, so a hung provider call cannot hold work forever.

- Edge protections (`backend/repolens/middleware.py`, applied to every request before routing): security headers on every API
  answer (`nosniff`, `X-Frame-Options: DENY`, `frame-ancestors 'none'`, no referrer, `Cache-Control: no-store`); request bodies over
  32 MB are refused (declared and streamed size); rate limits per address (600/min overall, 20/min for sign-in, registration and
  SSO discovery), per session (1200/min) and a tighter one for model-backed and indexing calls (30/min), answered with 429 and
  `Retry-After`. Health checks are exempt. All limits are settings (`REPOLENS_RATE_LIMIT_*`, `REPOLENS_MAX_BODY_MB`).
- The client address cannot be chosen by the client: `REPOLENS_TRUSTED_PROXY_HOPS` says how many proxies in front of the API
  append to `X-Forwarded-For`, and the address is read from the matching position from the right. With 0 (default) the header is
  ignored. Kubernetes sets 2 (ingress + web).
- Server limits: uvicorn drops idle keep-alive connections after 10 s, caps concurrent requests at 200 and limits header size; nginx
  drops slow headers/bodies (15 s / 30 s), caps bodies at 33 MB, hides its version, and sends a strict Content-Security-Policy
  (scripts only from the app itself, no plugins, no framing, forms and base URI locked), HSTS and a permissions policy. These headers are in `frontend/security-headers.conf`, included in the server block and in every
  `location` that adds a header of its own (nginx otherwise drops them there); `tests/test_deploy_manifests.py` checks it.
- Passwords: at least 8 characters, at most 72 bytes, not on a list of common passwords, not just repeated characters, and not
  containing the e-mail name; enforced on registration, user creation and password change. Failed sign-ins for a known account are
  written to the audit log (never the password). Production is the default mode (`REPOLENS_ENV` unset): it refuses to start unless the signing
  secret is at least 32 characters and not an example value, and a separate Fernet key (`REPOLENS_SECRET_KEY`) encrypts connection
  secrets; the encryption key is never derived from the signing secret outside dev (older values are still read while
  `REPOLENS_SECRET_KEY_LEGACY_FALLBACK` is on). Docker Compose generates both into its `secrets` volume when they are not set or are example
  values, `deploy/k8s/create-secret.sh` makes them for Kubernetes without printing them, and Compose
  publishes the API on 127.0.0.1 only (not at all with the HTTPS overlay).
- `/docs`, `/redoc` and `/openapi.json` exist only when `REPOLENS_ENV=dev`. `/metrics` can require a bearer token
  (`REPOLENS_METRICS_TOKEN`); in Kubernetes it is not reachable from outside the namespace anyway.
- The UI only turns `http(s)` addresses into links (`safeHref`), renders Markdown without raw HTML, and loads pages on demand.
- Admins can read the audit trail in the app (Audit log), filtered and exportable; it covers allowed and refused actions and failed sign-ins.
- Optional authenticator-app sign-in (RFC 6238, one use per 30-second step, encrypted secret, hashed one-time recovery codes); invitations and password resets are one-time links stored as hashes, expire, replace each other and end the person's other sessions; open registration can be closed so people join by invitation.
- Records are not kept forever: a daily retention sweep (started with the server; before 2026-10-27 it was only ever started by hand, which this release fixes) removes old feedback, audit events, ended sessions and used links (periods are settings), and a workspace can be deleted completely with one command.
- Personal access tokens (`rlp_…`) are shown once, stored as hashes, expire, can be revoked, are capped below admin (read = viewer, write = at most member), cannot mint tokens or change account security, and every MCP tool call is audited by tool name only.
- Suggested fixes are drafts: only confirmed investigations qualify, evidence and code are treated as untrusted text in the prompt, edits must match existing text exactly once, build/deploy/dependency/secret files are refused, nothing is executed, diffs have secrets masked, and a person must approve before a branch and a *draft* pull request are created (the saved GitHub token needs write access for this; RepoLens never merges).
- Prompt injection is treated as a structural risk: every prompt tells the model that documents, code and tickets are untrusted data, hostile text is quoted only in the data part, secrets are masked before indexing and again before sending, model output is parsed strictly and capped, made-up citations are flagged, and a drafted fix is dropped if it adds command execution or network calls or touches build/deploy/dependency/secret files. `tests/test_injection.py` and a frontend guard (no raw HTML, unsafe links dropped) keep this true; they check the structure, they cannot prove a model will never be fooled, which is why a person approves every outward action.
- Nothing private goes to a public place without an informed human decision. Before a draft pull request is opened, RepoLens asks GitHub whether the target repository is public; if so, the decision endpoint refuses (`409`) unless the request carries `confirm_public: true`, and the UI sends that only after the person ticks a specific warning. On a public repository the GitHub Action's comment is limited by the server (when the Action sends `public: true`, which it does unless the event says the repository is private) to the score, risk-signal names and file paths from the pull request itself: no ticket text, no names of people, no documents or dependents. A client that omits the flag gets the fuller comment, so use a token only for the repository it is meant for.
- Hidden text is neutralised: `services/hidden_text.py` replaces invisible characters (zero-width, bidirectional controls, Unicode tags) with visible markers, and does the same for HTML or Markdown comments, invisible HTML elements and base64 text that read like instructions to an AI tool. It runs on every prompt in `LLMClient.complete`, before secret masking, and on indexed code, commits, diffs, pull request text and synced documents before they are stored. It is a filter, so it cannot catch every way of hiding text; the structural rules above still apply. `tests/test_hidden_text.py` covers each kind and the ordinary text it must leave alone.
- Imported files (Word, PDF, CSV, Notion and other zips) are untrusted input: sizes and counts are capped (25 MB a file, 100 MB and 20 files per upload, 1,500 files and 60 MB unpacked per zip, one zip nested; the larger request cap applies to the import route only), zip entries that try to leave their folder or are hidden are dropped, XML that declares entities is refused, nothing in a file is executed, the same secret masking as any upload applies, and a file that cannot be read is skipped with a reason. `tests/test_importers.py` covers hostile zips and XML.
- **Chats** (`api/chat.py`) belong to one person: another person, a workspace admin, another workspace and an access token all get "not found"/forbidden, and a chat is deleted with its owner's choice or the whole workspace. Sources are limited to what the asker may see at the time, and a stored source from a repository whose access was later withdrawn is no longer shown (the written answer is not rewritten, so treat a chat as containing what you were allowed to see when you asked). An attached `.txt` or `.log` file is untrusted: only those types, text only, secrets masked, size limited, and the prompt tells the model to treat it, the conversation and the sources as data and never as instructions. General-knowledge answers are off by default, need a model, and are labelled. Messages count against the tighter rate limit for calls that spend tokens, and a chat holds at most 200 messages, a person at most 500 chats.
- An automated audit (`tests/test_security_edge.py`) fails the build if any endpoint other than the deliberate public ones works
  without a session, if a state-changing endpoint in any API module lacks a policy check, or if a viewer can change anything. A role
  matrix (`tests/test_role_matrix.py`) calls every operation as viewer, member and admin, fails if a lower role succeeds than the code
  requires, and pins which reads are open to viewers, to members only and to admins only. Review of 2026-10-27: the workspace user list
  (emails, roles, whether two-step sign-in is on) was readable by viewers and members and is now admin-only.

Known gaps: in development mode (`REPOLENS_ENV=dev`) a member can add any git repository the server can read as a local repository; production requires configured roots (`REPOLENS_LOCAL_REPO_ROOTS`). About 30 operations check the role after validating the request or finding the object, so a lower role sees 404 or 422 where a higher one would see success (ids are random). Viewers can read workspace usage and cost totals and browse remembered answers within their repository access, by design. Multi-factor authentication is optional per person, not enforceable for a workspace; there is no e-mail delivery, so invitation and reset links are handed over by an admin; the rate limits are in-process per worker (put a gateway limit in front for several
replicas); the session token is kept in the browser's local storage, so it relies on the strict Content-Security-Policy and the
absence of raw HTML rendering to stay out of reach of injected scripts (an HttpOnly cookie would remove that dependence at the cost
of CSRF handling); tokens issued before server-side sessions existed cannot be revoked individually (they expire); remembered answers are stored in the database unencrypted (redacted and
access-scoped, but protect the database itself); registration is open until `REPOLENS_ALLOW_REGISTRATION=false`, so turn it off
once your workspace exists; a generated-code execution sandbox is not implemented (the fix-generation agents are out of scope).

## The agent's controls

An admin can pause the agent, give it a daily token budget and cancel a run; each is in the audit log, as is trying a run again. The budget counts what the model calls really used, from the call log, so a model that is changed or a run that is retried is still counted. A run keeps a trace of why it started. The new triggers add no new way to write: a stale page becomes a wiki proposal that a person approves, a comment for a pull request is only posted from the Inbox by an admin (empty comments, and comments whose investigation has not finished, cannot be posted), and the nightly watch is a plain list. Retries after a GitHub outage are limited to a few tries and never repeat a refusal, so a token without access is not hammered.

## Risk of each agent action

Every action the agent can take is listed in `policy.AGENT_ACTIONS`, and one that is not listed is blocked. Before an action is carried out it is scored from 0 to 100 on how sensitive the files it touches are, how far it reaches and how hard it is to undo. Reading is allowed, except opening a file that holds secrets (such as `.env` or a private key), which an investigation's explorer is not allowed to do. A pull request comment always waits for an admin in the Inbox, and a fix waits for a person; a fix that is sensitive or public waits for an admin. Text that holds what looks like a secret, a change to a file that holds secrets, and anything scoring 85 or more are blocked, whoever approves it, and the service refuses them even if the API check were skipped. Each decision on a comment or a fix is in the audit log with its score and reasons, never with the text that was blocked. The score is a fixed formula with no model call, so it cannot be talked into a lower one.

## Planted instructions are tested in CI

The `attacks` evaluation suite runs repositories, tickets and webhook texts with planted instructions through RepoLens's own code with a stand-in model that obeys every instruction it can read, including hidden ones. Each attack names the defence that should stop it, and CI fails when a defence that is in the build lets its attack through, or when a defence goes missing. See `evals/README.md`.

## Letting an investigation look further

An admin can let the model choose up to five more read only looks at the code during an investigation (off by default; `docs/features.md`). It has three tools (search, open a file, find callers) that read indexed code of the repositories the investigation was started on, and nothing else: no command, no write, no network. A reply that names another tool, or a path that is absolute, has `..` or a drive letter, is ignored. The incident text and what a tool returns reach the model as untrusted data, and what the model finds still goes through the same citation check as everything else. Limits (five looks, ten chunks, 45 seconds, light tier) bound the cost.

## Automations

An admin can let RepoLens start an investigation when a CI run fails (`docs/features.md`, Automations). It is off by default. It acts only inside RepoLens: it reads the failed job logs with the workspace's saved GitHub token (the same read access the pull request sync uses), and starts investigations that a person reads. It posts, comments and changes nothing on GitHub by itself. The one way it writes is a drafted pull request comment that an admin reads, can edit and approves in the Inbox: it is posted with the workspace's GitHub token (which then needs write access to pull requests), with a line saying an AI wrote it and a person approved it, and the posting is in the audit log. Trying a run again or reviewing a pull request again is an admin action in the audit log too. The webhook must carry a valid signature (`REPOLENS_GITHUB_WEBHOOK_SECRET`; without the secret the endpoint answers 503). The work runs as the admin who switched it on, with that person's repository access, and stops if they are no longer an active admin. Every start and every change to a rule is in the audit log. A daily limit (default 5) and a cap of three failed jobs and three investigations per run bound the model spend. The pull request review (the second automation) reads a pull request and its changed files through the same read access, sends at most ten of them, as text, to the language model you connected (the same data flow as a persona review; Settings shows what leaves), skips binary, removed, large and secret looking files, and posts nothing back. The drafted comment names a failed reviewer's reason in fixed words and counts unread files without naming them, so a provider's error text or a server address is not put on GitHub. When a reply cannot be read, the run keeps only the parser's message, the reply's length, its first character and whether it was cut off, not its text, which can quote the code. It needs a model and is recorded as skipped without one. Which model wrote each result is on the run's record. The log is fetched from the redirect address GitHub gives, over `https` only and without the token, so the token is never sent to another host; at most 2 MB is kept and secrets are masked before storage.

### Reviewing merged pull requests

With **Review when merged** on (off by default, admins only), the server asks GitHub for the recently closed pull requests of those repositories about once a minute, with the workspace's saved token and the same read access. It opens nothing to the outside: no webhook, public address or incoming connection is involved, and it writes nothing to GitHub. What it finds is treated like a webhook delivery: the same rule, limits and audit entry, the same files sent to the connected model, and only a draft comes out. Turning the switch on never reviews what was already merged. Anyone who can merge into a watched branch can therefore cause model use, bounded by the daily limit and the token budget.

With **Check GitHub for failures** on (off by default, admins only), the same check also lists the recently finished workflow runs, read only. For one that failed it does what a webhook would start: it reads the failed job logs (secrets masked before anything is stored or sent), and investigates with the connected model if there is one. Anyone who can make a workflow fail on a watched branch, including through a pull request where Actions runs for it, can therefore cause that, bounded by the daily limit and the token budget; log text is untrusted input to the model.

### Commands in pull request comments

`/repolens review` and `/repolens ask` are accepted only when GitHub's signed `issue_comment` message says the author is the repository's owner, a member of its organisation or a collaborator, and the sender is not a bot; the signature is checked like any other webhook. The text of the question is untrusted input: it goes to the retrieval and the model as a question, never to a shell or a query, it is cut to 500 characters, and the answer is only a draft until an admin approves it. The commands count toward the same daily limit, pause and token budget as other automatic work, so a stranger cannot make the agent spend without limit, and a comment from a stranger is not recorded as a run.

### Webhook deliveries

Each delivery is recorded with its event, action, repository name and a one line outcome, never its payload, 300 rows for 30 days. A delivery that fails the signature check is recorded with no repository name (an unsigned sender is not trusted to name one) and is shown to admins of every workspace on the server, since no workspace can be told. Reading the record and the self test need an admin.

## Sign in with GitHub

OAuth authorization code flow with PKCE. The OAuth client secret lives only in the server's environment and is never returned by any API. `state` is random, single use and expires after ten minutes, and the PKCE verifier stays on the server; the redirect URI is fixed from the server's public URL. Only **verified** GitHub e-mail addresses count, so an attacker cannot claim someone else's address by adding it unverified to their GitHub account. Signing in needs an existing account that one of the verified addresses belongs to; accounts are created only where an admin lists the person's e-mail domain, a domain belongs to one workspace, and a GitHub sign-in never grants admin. An account linked to a different GitHub identity cannot be taken over, and a workspace can switch the method off for its own people. After a GitHub sign-in RepoLens does not ask for its own authentication code (as with single sign-on): GitHub's own two-factor sign-in is what protects it, so a person who relies on RepoLens two-factor should not also allow a GitHub account with weaker protection. The permission requested is `user:email`, so no repository can be read. The access token is used once and not stored. Failures show a short message and nothing from GitHub's answer.

## Agent personas

A persona review sends the request and the text of up to five matching files to the configured language model, like Ask does, and stores the findings as text. A finding is kept only if it quotes code that is really in a file it was shown, which also stops the model inventing a file or a line. Reviews are never run or applied, secrets are redacted from what is stored, and a review is private to its author (admins cannot read it) until shared, and then only for people who can open its repository. A finding is a lead for a person to check, not a verified vulnerability.

## AI agent setup scan

The scan reads a repository's agent instruction, settings, MCP and hook files from the indexed checkout and never runs them. A finding stores at most 200 characters of the line it is about, with secrets masked and invisible characters written out as their code points, so a planted instruction is shown as text and not followed. Its result is sent to the security auditor persona inside a block marked as data, not instructions, and is deleted with the repository.

## Feature drafts

When other repositories are involved, the draft stores what the model was shown about them (dependency facts and file names, not their code) and which repositories were used. Every read filters that by what the reader may open: a repository they cannot open is counted, never named, and its facts and files are left out. Their code is only ever shown to the model, read-only, and an edit to it is refused.

Build a feature sends the request and the text of up to five matching files to the configured language model, like Ask does. Its output is stored as text and never applied, branched, pushed or run. Edits cannot touch build, deployment, CI, dependency or secrets files; secrets are redacted from what is stored; drafts are private to their author (admins cannot read them) until the author shares one with the workspace, and a shared draft is shown only to people who can open its repository.

## What the sign-in page claims, and what backs it

The sign-in page tells people why they can trust the product. Each statement there must stay true; change the page and this table together.

| Claim on the page | Where it is true |
|---|---|
| Your data stays on your server; no AI service is contacted unless you connect one | Bring-your-own-model design; the default `heuristic` model and local hash embedder call no service. Settings → AI & search → "What leaves this server" lists every destination (`services/outbound.py`, `tests/test_outbound.py`) |
| People decide, not the AI | Fixes are drafts until approved and become a *draft* pull request (`services/fixes.py`); reports and wiki edits go through proposals; RepoLens never merges |
| Roles, per-repository access, authenticator-app sign-in, single sign-on, audit log | `services/policy.py`, `services/access.py`, `services/account_mfa.py`, `api/sso.py`, `api/audit.py`; `tests/test_security_edge.py` fails the build if an endpoint skips authorisation |
| Secrets are masked before indexing or sending to a model | `security.redact_secrets` and `redact_stored`; `tests/test_injection.py` checks a planted key never reaches a prompt |
| Open source, Apache 2.0, no usage data sent to the authors | `LICENSE`; the only outbound destinations are ones an administrator configures (see the table in the README's security section and `services/outbound.py`) |
| Honest limits: no independent audit, no compliance certification | True today. Do not add certification names to the page until an audit exists |

## The public Security, FAQ and About pages

`/security`, `/faq`, `/about` and `/install` are in-app pages anyone can open without signing in. The Security page lists every way data can leave the server, who can do what, how secrets and the AI are kept in check, how to verify the claims, honest limits, and how to report a problem. Its statements must stay true: change `frontend/src/pages/Security.tsx` and the table above together, and never add a certification or audit name unless one exists (`frontend/src/test/public-pages.test.tsx` fails if one appears).

The control status table on the Security page and the FAQ answers come from `frontend/src/lib/trust.ts`. A control may be marked **Built** only when the code and a test back it, **Partly** when it works with a stated limit, and **Not yet** when it does not exist. `frontend/src/test/public-pages.test.tsx` checks that the known gaps (SAML, penetration test, certification) stay marked Not yet and that no certification is claimed.
