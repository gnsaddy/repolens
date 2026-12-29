# Operations: backups, restore, upgrades

## What to back up

Everything RepoLens remembers is in PostgreSQL: users, sessions, repositories, the search index, the knowledge graph, wiki pages,
investigations, the answer memory, settings and connection secrets (encrypted). Git clones under `/data/repos` are a cache and are
rebuilt from the remote on the next index. Keep a copy of your secrets (`REPOLENS_SECRET_KEY`, `REPOLENS_JWT_SECRET`) somewhere safe
and separate: **encrypted connection secrets in a restored database cannot be read without the same `REPOLENS_SECRET_KEY`**.

## Kubernetes

### Creating the secret

```bash
deploy/k8s/create-secret.sh                    # the current kubectl context; or: create-secret.sh --context staging
```

It needs `kubectl` and `openssl`, creates the `repolens` namespace if it is missing, and makes the Secret `repolens-secrets` with a
random sign-in secret, encryption key and database password. Run it again after an upgrade: it only fills in a sign-in secret or
encryption key that is missing or still an example, and never changes a real value. It stops, and changes nothing, when the cluster
cannot be reached, when the Secret is gone but the database volume is still there (restore the Secret from your copy), and when a
Secret that needs a value is managed by another tool (Sealed Secrets, External Secrets). For your own PostgreSQL, set
`REPOLENS_DATABASE_URL` when you run it. Then keep a copy outside the cluster:
`kubectl -n repolens get secret repolens-secrets -o yaml > repolens-secrets.yaml` (this file holds the real values).

### Backups

`deploy/k8s/backup.yaml` adds a nightly `CronJob` (02:15 UTC) that writes a compressed dump (`pg_dump -Fc`) to its own volume
`repolens-backups`, checks the file can be read back (`pg_restore --list`), and deletes dumps older than 14 days
(`RETENTION_DAYS`). It runs with the same restricted security settings as the other pods and may only talk to PostgreSQL.

- Run one now: `kubectl -n repolens create job backup-now --from=cronjob/postgres-backup && kubectl -n repolens logs -f job/backup-now`
- A backup on the same disk as the database does not survive losing that disk. Copy the dumps off the cluster (object storage, a
  backup agent, or `kubectl cp` from a pod that mounts `repolens-backups`). For a managed PostgreSQL, use its own snapshots and
  point-in-time recovery instead and drop this job from `kustomization.yaml`.

### Restore

1. Stop writes: `kubectl -n repolens scale deploy/api --replicas=0`.
2. Restore into a new database first and check it:
   ```bash
   # a throwaway pod that mounts the backups volume and has the postgres tools
   kubectl -n repolens run restore --rm -it --restart=Never --image=pgvector/pgvector:pg16 \
     --overrides='{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":999},"containers":[{"name":"restore","image":"pgvector/pgvector:pg16","stdin":true,"tty":true,"command":["bash"],"env":[{"name":"PGPASSWORD","valueFrom":{"secretKeyRef":{"name":"repolens-secrets","key":"POSTGRES_PASSWORD"}}}],"volumeMounts":[{"name":"b","mountPath":"/backups","readOnly":true},{"name":"t","mountPath":"/tmp"}]}],"volumes":[{"name":"b","persistentVolumeClaim":{"claimName":"repolens-backups"}},{"name":"t","emptyDir":{}}]}}'
   # inside it (the pod needs the label app=backup to reach the database; add --labels=app=backup to the command above)
   ls /backups
   psql -h postgres -U repolens -d postgres -c 'create database repolens_restore'
   pg_restore -h postgres -U repolens -d repolens_restore --no-owner /backups/repolens-YYYYMMDDTHHMMSSZ.dump
   psql -h postgres -U repolens -d repolens_restore -c 'select count(*) from users'
   ```
3. To replace the live data: drop and recreate the `repolens` database (or restore into it with `--clean --if-exists`), then
   `kubectl -n repolens scale deploy/api --replicas=1`. The API applies any newer migrations when it starts.
4. Open the app, sign in, and open a repository and a wiki page. Then drop `repolens_restore`.

Rehearse a restore once now and after any big change; an untested backup is a hope, not a backup. This procedure was run end to end
on a real cluster when the job was added (dump, read-back check, restore of the data into a new database).

## HTTPS and certificates

Run RepoLens over HTTPS anywhere other than your own laptop: sign-in tokens and everything you ask travel over the network. The app serves plain HTTP behind a proxy that holds the certificate. Set `REPOLENS_ENV=prod`, and point a DNS name at the proxy first, since every route below needs one.

**Kubernetes.** The Ingress (`deploy/k8s/web.yaml`) already asks for a TLS secret named `repolens-tls`. Fill it in one of two ways.

1. **Bring your own certificate** (from your company CA or any certificate authority). Use the full chain, with the server certificate first and then the intermediates, and an unencrypted key:
   ```bash
   kubectl -n repolens create secret tls repolens-tls --cert=fullchain.pem --key=privkey.pem
   ```
   To renew, run the same command with the new files (`kubectl ... --dry-run=client -o yaml | kubectl apply -f -`). Nothing else changes.
2. **Automatic certificates with cert-manager** (for example from Let's Encrypt, renewed for you). Once per cluster, install [cert-manager](https://cert-manager.io/docs/installation/) and apply your edited `deploy/extras/cluster-issuer-letsencrypt.yaml` (it needs your e-mail; start with the staging server). Then enable the component in your overlay (`components: [../../components/cert-manager]`). Port 80 must reach the ingress controller for the challenge. Watch it with `kubectl -n repolens get certificate`, which should say `READY True` in a minute or two.

If TLS ends at a cloud load balancer instead, remove the `tls` block with an overlay patch and keep the ingress as the plain HTTP backend.

**Docker Compose.** Put Caddy in front, which gets and renews a free certificate for a public host name by itself:
```bash
REPOLENS_DOMAIN=repolens.example.com docker compose -f docker-compose.yml -f docker-compose.tls.yml up -d
```
It needs Docker Compose 2.24 or newer, and ports 80 and 443 reaching the machine. The web port moves to `127.0.0.1`, so plain HTTP is no longer reachable from outside. To use your own certificate, put `fullchain.pem` and `privkey.pem` in `./certs` and replace the first line inside the `Caddyfile` block with `tls /certs/fullchain.pem /certs/privkey.pem` (see `deploy/caddy/Caddyfile`).

**Check it.** `curl -vI https://repolens.example.com/healthz` should show a valid certificate and `200`, and the sign-in page should show the padlock. If the browser says the certificate is "Kubernetes Ingress Controller Fake Certificate", the `repolens-tls` secret is missing or was issued for a different host name than the one in the Ingress.

**Proxy hops matter.** Behind a proxy the app only sees the proxy's address, so sign-in and API rate limits would be shared by every user. `REPOLENS_TRUSTED_PROXY_HOPS` tells it how many proxies to trust for the real client address. It is `2` in the Kubernetes config (ingress and the web container) and in `docker-compose.tls.yml` (Caddy and the web container). Leave it at `0` when nothing in front of RepoLens is under your control, because a larger number lets a caller forge their own address.

## Deploy with Argo CD (GitOps)

With Argo CD the cluster pulls its configuration from git, so CI needs no access to the cluster, every change is a reviewed commit, and a rollback is a revert. Argo CD itself is installed separately ([install guide](https://argo-cd.readthedocs.io/en/stable/getting_started/)).

What is in the repository:

| File | Purpose |
|---|---|
| `deploy/k8s/` | The base: everything the app needs |
| `deploy/overlays/production/` | Your environment: release tag, host name, and the certificate option (images, host and CORS origin are patched here) |
| `deploy/components/cert-manager/` | Optional add-on for automatic certificates |
| `deploy/argocd/application.yaml` | The Argo CD application: watches an overlay, syncs automatically, prunes removed objects, and reverts manual changes |
| `deploy/argocd/config-repo-example/` | The usual layout: a small private configuration repository that points at a released version of RepoLens |

Steps:

1. **Make your configuration repository** (or fork this one). Copy `deploy/argocd/config-repo-example/kustomization.yaml` into it, then set your host name and the release (`?ref=` and the image tags). Check that it builds: `kubectl kustomize .`.
2. **Create the secret once**, outside git: run `deploy/k8s/create-secret.sh`, or manage it with Sealed Secrets, External Secrets or SOPS so an encrypted form can live in git. The certificate secret (`repolens-tls`) follows the same rule, unless you use cert-manager.
3. **Point Argo CD at it.** Edit `deploy/argocd/application.yaml` (`repoURL`, `targetRevision`, `path`) and apply it: `kubectl apply -f deploy/argocd/application.yaml`. For a private repository, give Argo CD a read credential first.
4. **Release by pull request.** Tag a version in this repository (the CD workflow then publishes the images), then change the `?ref=` and the image tags in your configuration repository. Argo CD shows the diff and syncs it.
5. **Leave the push-style deploy off.** It is off by default: the CD workflow only publishes images and never needs a kubeconfig. It deploys from CI only if you set the repository variable `DEPLOY_MODE` to `kubectl` (and the `KUBECONFIG_B64` secret).

Things to know: images are tagged with the app's version, such as `0.2.6` (there is no `latest`), and exist only after CI passed on `main` and CD published them. A release tag is shaped like `v0.2.6` (a label such as `v0.2-beta` does not build any; the app's own label, `v0.2.6`, now matches the release tag); `selfHeal` undoes edits made by hand with `kubectl`, which is the point; replica counts are left to the autoscaler; and Argo CD does not manage the ingress controller, cert-manager, the cluster issuer or the secrets above.

## Upload size limits

Document imports accept **25 MB a file**, up to 20 files and **100 MB** in one upload. Three layers must agree, and all are set in this repository: the API (`REPOLENS_MAX_UPLOAD_MB`, default 100, applies only to the import route; every other request stays at `REPOLENS_MAX_BODY_MB`, 32), the web container (`client_max_body_size 101m` in `frontend/nginx.conf`), and on Kubernetes the ingress (`nginx.ingress.kubernetes.io/proxy-body-size: "101m"` in `deploy/k8s/web.yaml`; the controller's own default is only 1 MB). If you put another proxy or load balancer in front, raise its body limit and read timeout to match (Caddy needs nothing). Reading a large PDF takes time (the first 400 pages are read); the proxies allow 300 seconds. Files are uploaded as ordinary multipart files, not encoded, so a 25 MB file is 25 MB on the wire.

## How long indexing takes

Indexing reads every file at the indexed commit, splits it into chunks, turns each chunk into a vector, saves them, and builds the knowledge graph. On one machine with the built-in embedder and SQLite, measured here:

| Repository | Files | Chunks | Indexing time |
|---|---|---|---|
| RepoLens itself | 398 | 2,562 | 11.5 s |
| Synthetic Go project | 307 | 2,414 | 5.9 s |
| Synthetic Go project | 3,075 | 24,150 | 49.8 s (127.7 s before the fix below) |

Time now grows in step with size, about 2 ms per chunk, so a repository ten times larger takes about ten times as long. PostgreSQL adds the cost of keeping the vector index up to date, so expect it to be slower than these numbers. A very large project (for example Kubernetes, several hundred thousand chunks) still takes many minutes; for a demo or beta, pick a repository of a few thousand files.

An earlier version took far longer than size alone explains: resolving each import scanned every file path in the repository, so the work grew with files times imports times files (about 78 of 128 seconds on the 3,075-file case, and hours on Kubernetes). It now uses lookup tables built once per repository. `tests/test_import_index.py` checks that the lookups return exactly what the scan did, and that a lookup does not slow down as the repository grows.

To keep a beta predictable, index a repository you have sized first, and watch the first run on a copy of the data. Per-file size is capped (`REPOLENS_MAX_FILE_BYTES`, 400,000 bytes by default); there is not yet a cap on the number of files or the total size.

## Docker Compose and local runs

```bash
make backup                       # writes backups/repolens-<time>.dump from the compose database
make restore file=backups/repolens-20261025T021500Z.dump   # restores into a new database named repolens_restore
```

## Models on your own hardware

Run the model server (Ollama, LM Studio, vLLM) where the API can reach it, then add it under Settings, AI and search, as a **Local model** (see `docs/features.md`).

* **Compose:** use `http://host.docker.internal:11434/v1` for a server on the same machine, and make the server listen on an address the container can reach. Do not expose it to a network you do not trust: Ollama has no key of its own.
* **Production:** set `REPOLENS_LOCAL_MODEL_HOSTS`, for example `host.docker.internal:11434`. In Kubernetes also allow the traffic in the network policy.
* **Slow hardware:** raise `REPOLENS_LOCAL_MODEL_TIMEOUT_S` (default 600) together with the proxy's read timeout (`proxy_read_timeout` in `frontend/nginx.conf`, or the ingress annotation; both 660).
* **Context window:** set it to 16,000 tokens or more where the model and memory allow.
* **Search model:** an embedding model is a second, separate choice (Settings, AI and search, **Local search model**). Changing it holds every new vector in memory before the swap (about 60 MB for 20,000 chunks of 768 numbers, plus overhead). On PostgreSQL a change of size resizes columns, so the database user must own the tables; take a backup first. With several API replicas the choice applies to all of them at once, but the progress of a change is tracked by the replica that runs it.

## Logs: size and rotation

Logs are JSON lines. They are written as they happen and never kept in memory, so they cost disk, not RAM (the server's own
in-memory history is a few hundred small samples for the Insights page).

- **What is logged:** application events, warnings and errors, and one line per API request: `METHOD /path status time caller`
  (about 100 bytes). The query string is never logged, because it can contain what someone searched for. Health checks and the screens
  that poll the server every few seconds are logged only when they fail. The HTTP client's own request lines are off for the same
  reason. At a steady 10 requests per second that is roughly 85 MB a day of access lines before rotation.
- **Bounding it:** set `REPOLENS_LOG_FILE=/path/repolens.log` and the file rotates at `REPOLENS_LOG_MAX_MB` (10) keeping
  `REPOLENS_LOG_BACKUPS` (5) older files, so at most 60 MB; only warnings and errors then go to standard output. Without a log file,
  everything goes to standard output: Docker Compose caps it at 5 files of 10 MB per container (`docker-compose.yml`), and Kubernetes
  rotates container logs itself (the kubelet defaults to 10 MiB and 5 files per container). Ship logs to a central system if you
  need more than that history.
- `./run-local.sh` writes `.run/repolens.log` (rotating); `.run/api.log` holds only start-up output and errors.
- The database also grows: the daily retention sweep below keeps audit events, feedback and old sessions bounded.

## Monitoring RepoLens

- **In the app:** Insights → *RepoLens health* (admins) shows each background job, repository counts by status and the last saved-question run.
  The same data is at `GET /api/metrics/health` (`"ok": false` plus a list of problems).
- **For Prometheus:** scrape `/metrics` (set `REPOLENS_METRICS_TOKEN` and send it as a bearer token). Alerts worth having:
  - a loop stopped: `time() - repolens_job_last_success_timestamp_seconds{job="daily-reindex"} > 2 * 86400` (use each loop's own interval);
  - a loop is raising: `increase(repolens_job_failures_total[1h]) > 0`;
  - indexes failing: `repolens_repositories{status="error"} > 0`, or `increase(repolens_index_runs_total{status="failed"}[1d]) > 0`;
  - slow indexing: `histogram_quantile(0.95, rate(repolens_index_seconds_bucket[1d]))`;
  - answers getting worse: `repolens_quality_pass_ratio` dropping (updated by every saved-question run, including the automatic one after an index);
  - model trouble: `rate(repolens_answers_total{mode="failed"}[15m]) > 0`.
- **Automatic quality check:** after an index finishes and something changed, saved questions run once (free, no model). Tune with
  `REPOLENS_AUTO_QUALITY_CHECKS` (true) and `REPOLENS_AUTO_QUALITY_DELAY_S` (120).

## Reviewing merged pull requests

When a pull request rule has **Review when merged** on, the API asks GitHub for closed pull requests every `REPOLENS_MERGE_CHECK_SECONDS` (60; the shortest used is 30; 0 turns it off). Each look is one GitHub request for each watched repository, so 20 repositories every minute use 1,200 of the 5,000 requests an hour a token is usually allowed; raise the number for many repositories. A CI failure rule with **Check GitHub for failures** uses the same loop and setting, with one more request for each repository it watches. The loop is `merge-check` in Insights, RepoLens health (shown as GitHub checks), and in `/metrics`. What it could not read is shown on the Agent page (kept in memory, so a restart clears it until the next look).

## When a repository is not being checked for changes

The first check runs 15 minutes after the server starts, then every `REPOLENS_AUTO_REINDEX_HOURS` (24; 0 turns checks off). The timer
is not saved, so each restart starts it again: a server restarted more often than every 15 minutes never checks. When a check fails,
the repository card shows why and the index stays as it was.

| The card says (git said) | What to do |
|---|---|
| The saved access token was rejected (`could not read Username ... terminal prompts disabled`) | Connect GitHub or Bitbucket again under Settings. The saved token is sent to its host even for a public repository, so a bad token also stops public ones. |
| Asked for a sign in and there is no saved token (the same git message) | Connect the account, and check the address: a host can answer this way for a repository that does not exist. |
| The folder does not exist on this server (`cannot change to <path>`) | Fix the path. In Docker, mount the folder into the API container. |
| Git will not read the folder (`dubious ownership`) | Add the folder to `safe.directory` for the user that runs the API. |

## Retention and deleting data

A daily job removes what is no longer useful: remembered answers past their lifetime, feedback older than 365 days, audit events older
than 730 days, ended sign-ins and used or expired invitation links older than 30 days. Change the periods with
`REPOLENS_RETENTION_FEEDBACK_DAYS`, `_AUDIT_DAYS`, `_SESSIONS_DAYS` and `_INVESTIGATION_DAYS` (0 keeps that kind forever; investigations
are kept until someone deletes them unless you set a period). Admins can run it immediately from the API
(`POST /api/settings/retention/run`).

To delete a whole workspace (a test one, or for a deletion request): `python -m repolens.devtools.delete_workspace --email <any person
in it>` shows what is there; add `--yes` to delete. Take a backup first. It cannot be undone.

## Background work and restarts

Indexing, syncs, investigations and automatic agent runs wait in the database (the `jobs` table), so a restart, a crash or
a rolling update loses none of them: queued work runs once the API is back, and work a stopped process was holding is
taken again after `REPOLENS_JOB_LEASE_SECONDS` (300). Several API replicas share the work safely on PostgreSQL. To look at
it, query the table, for example `SELECT task, status, attempts, run_after, error FROM jobs ORDER BY created_at DESC`.
A row with status `failed` says why in `error` and is removed after a week. `REPOLENS_JOB_WORKERS=false` turns the workers
off on a process that should only serve requests; at least one process must keep them on, or nothing runs.

## Upgrading

Images run `alembic upgrade head` on start, so deploying a new image migrates the database. Take a backup first
(`kubectl create job --from=cronjob/postgres-backup`), and read the **Upgrade notes** in `changelog/` for the versions you skip.
After changing `REPOLENS_EMBEDDING_*`, run `python -m repolens.devtools.reembed` (`--dry-run` shows what it would use). It computes new vectors from the stored text and swaps them in one transaction; nothing is cloned or indexed again. A model chosen in Settings overrides these variables until an admin returns to the server default.

**If you ran the reembed tool of 0.2.4 or earlier**, unchanged code chunks and older commits kept no vector (PostgreSQL) or the old model's vector (SQLite) after the re-index that followed. Running the tool once more repairs this.

### Upgrading to separate secrets (production by default)

From this version RepoLens starts in production mode unless `REPOLENS_ENV=dev` is set, and production refuses to start
without a real sign-in secret (`REPOLENS_JWT_SECRET`, 32 or more random characters, not an example value) and a separate
encryption key (`REPOLENS_SECRET_KEY`, a Fernet key). The error names what is missing and how to make it.

* **Kubernetes:** run `deploy/k8s/create-secret.sh` before you apply the new version. It adds what `repolens-secrets` is missing
  and keeps every real value (see [Creating the secret](#creating-the-secret)). Connection secrets saved while
  `REPOLENS_SECRET_KEY` was empty were encrypted with a key
  derived from `REPOLENS_JWT_SECRET`; they are still read (`REPOLENS_SECRET_KEY_LEGACY_FALLBACK=true`, the default) and are
  written with the new key the next time each connection is saved.
* **Docker Compose:** the API now runs in production and keeps its secrets in the `secrets` volume. Leave
  `REPOLENS_JWT_SECRET` and `REPOLENS_SECRET_KEY` empty and they are generated on first start into
  `/data/secrets/repolens.env`; set them in `.env` to choose your own (a value in `.env` wins). An `.env` copied from an older
  `.env.example` needs no edit: its example sign-in secret is ignored and a generated one is used. `make backup` copies the
  generated file next to the database dump (without a clone:
  `docker compose cp api:/data/secrets/repolens.env ./repolens-secrets.env`). Everyone signs in again once, because the sign-in secret
  changed. Connections saved under the old built-in development secret are still read while the fallback is on. The API
  port is now published on 127.0.0.1 only; the web app on :8080 proxies `/api` for everyone else, and the HTTPS overlay does
  not publish the API at all. The API docs (`/docs`) are only served in dev.
* **A laptop:** `./run-local.sh` and `make dev-api` set `REPOLENS_ENV=dev` for you. Without `REPOLENS_JWT_SECRET`, dev
  generates one into `./data/secrets.env` instead of using a known string.
* Once every connection has been saved again or re-entered, set `REPOLENS_SECRET_KEY_LEGACY_FALLBACK=false` so that only
  `REPOLENS_SECRET_KEY` can decrypt them.

## Versions and releases
The app is at **v0.2.6**. The number lives in `backend/repolens/__init__.py` (`VERSION_LABEL`, with the same number as `__version__` for packaging), `frontend/src/lib/version.ts` and `frontend/package.json`; `tests/test_version.py` fails if they disagree. The image tags in `deploy/` (and the `?ref=` in the example settings repository) carry it too; `tests/test_deploy_files.py` fails if one is left behind. `GET /healthz` returns it (`{"status": "ok", "version": "v0.2.6"}`), which is the quickest way to see what a server runs. To make a version: work on a branch named after it (`0.2.6`), change the number in those places (and the changelog file, which is named after it), commit, open a pull request into `main` and merge it once CI passes; CI then runs on `main` and the CD workflow publishes the images at that version. Push a tag with the same number, for example `v0.2.6`, only when you also want to deploy to a cluster. The deploy workflow (`cd.yml`) only starts on tags shaped like `vMAJOR.MINOR.PATCH`, so a tag such as `v0.2-beta` publishes nothing.

### What a release tag does
The CD workflow (`.github/workflows/cd.yml`) starts when the CI workflow finishes on `main`, and when a tag shaped like `v0.2.6` is pushed or it is run by hand. Its **publish** job builds `repolens-api` and `repolens-web` and pushes them to `ghcr.io/<owner>/` tagged with the app's own version read from `backend/repolens/__init__.py` (without the `v`). So until the version number changes, each commit on `main` whose CI run passed replaces the images of that version; a tag must equal that version or the run stops. Nothing is published for a failed CI run or a pull request, and a tag or a manual run publishes only if CI already passed for that commit (the **CI must have passed for this commit** step looks it up, which is why the job may read Actions). After a push to `main` has published its images, the **release** job gives that commit the tag `v<version>` (for example `v0.2.6`) and a GitHub Release (the changelog as its notes, the image names, a compare link) if they do not exist yet. To make the Release for an older version, run the **Release** workflow from the Actions tab with that version; an existing tag is never moved, so the first green commit of a version is the release. A tag made this way does not start another run (GitHub ignores events from the workflow token), so it neither rebuilds the images nor deploys; push a tag yourself to deploy. That is all it does by default. The **deploy** job applies the images to a Kubernetes cluster with `kubectl`. It runs only for a tag (never for a push to `main`), only when the repository variable `DEPLOY_MODE` is set to `kubectl` (a *repository* variable under Settings, Secrets and variables, Actions, Variables; an environment variable is not visible to the job condition) and the `KUBECONFIG_B64` secret holds a kubeconfig. Without a cluster, or with Argo CD, leave it unset. Releases before this change deployed unless `DEPLOY_MODE` was `gitops`; anyone relying on that must now set `kubectl`.

### Trying suggested fixes on a real repository

The suggested fix flow (`docs/features.md`, Suggested fixes) is tested against a mock GitHub. Before relying on it, try it once for real on a repository you do not mind changing, so a mistake costs nothing. RepoLens never merges: the worst it makes is a branch and a draft pull request, which you can close and delete.

1. **Use a throwaway repository** you own (a private one is fine) with a small Python or JavaScript file that has an obvious bug, and add it to RepoLens.
2. **Give the saved token write access to it only.** A fine grained token for that one repository with **Contents: Read and write** and **Pull requests: Read and write**; a classic token needs the `repo` scope. Save it under Settings, GitHub.
3. **Index it, investigate the bug, mark the root cause as confirmed** (a fix is drafted only from a confirmed cause), then choose **Propose a fix**.
4. **Read the line under the fix.** It should say the token can push to the repository and name the branch. If it says the token can read but not push, the token lacks the permission: fix that first.
5. **Approve.** Check on GitHub that the branch `repolens/fix-<id>` exists, that it has one commit per changed file, and that a draft pull request is open with the explanation and the tests to run.
6. **Try the refusal too.** Remove **Pull requests: Read and write** from the token, approve a second fix, and check that the message names that permission and that no branch is left behind. Restore the permission and press **Try again**.
7. **Clean up:** close the pull request and delete the branch.

### What publishing images costs
Release images go to GitHub's container registry, `ghcr.io`. **It is free for public packages and public images**: anyone can pull them, and storage and transfer are not billed. Private images count against the storage and transfer allowance of your GitHub plan (pulls from GitHub Actions are free), and GitHub changes those limits, so check your account's billing page before publishing a private image. A new package may start private: check its visibility under the package's settings on GitHub, and make it public if you want others to pull it without signing in.
