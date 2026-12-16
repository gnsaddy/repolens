# Tests against real services

The normal suite (`make check`, CI on every pull request) talks to no outside service: GitHub, Jira and the model
providers are replaced by recorded answers. That keeps it fast and needs no secrets, but it cannot notice when a real
service changes. The tests in `backend/tests/integration` close that gap. They are **off by default** and never run on
a pull request.

## Turning them on

Set `REPOLENS_IT=1`, then the settings of each service you want to test. A test whose service has no settings is
skipped and says which variables are missing, so you can test one service at a time.

```bash
cd backend
REPOLENS_IT=1 REPOLENS_IT_GITHUB_TOKEN=... REPOLENS_IT_GITHUB_REPO=your-org/repolens-sandbox pytest -rs tests/integration
```

Settings come only from the environment, never from a file in the repository. Use a password manager or your shell's
secret store, and never paste them into an issue or a log.

| Service | Variables | What the tests do |
| --- | --- | --- |
| GitHub | `REPOLENS_IT_GITHUB_TOKEN`, `REPOLENS_IT_GITHUB_REPO` (owner/name) | Read the sandbox repository (account, default branch, pull requests, CI runs, a file), check that a wrong token is refused, then connect it in the app, index it and sync its pull requests. |
| GitHub, writing | also `REPOLENS_IT_GITHUB_WRITE=1` | On a throwaway branch, edit `README.md`, open a draft pull request, comment on it, then delete the branch (which closes the pull request). |
| Jira | `REPOLENS_IT_JIRA_URL`, `REPOLENS_IT_JIRA_TOKEN`, `REPOLENS_IT_JIRA_ISSUE` (a key), `REPOLENS_IT_JIRA_EMAIL` (Cloud), `REPOLENS_IT_JIRA_DEPLOYMENT` (`cloud`, the default, or `datacenter`) | Read the account and the sandbox issue, find it by search, check that a wrong token is refused, then check, save and test the connection in the app. Read only. |
| A running RepoLens | `REPOLENS_IT_BASE_URL` (the web address), `REPOLENS_IT_GIT_URL` (a small public repository) | Check health and the security headers on pages, sign up a throwaway workspace, add the repository and wait for the background workers to index it. Point it only at a test install. |

## The sandboxes

Keep them apart from anything real, because the tests sign up workspaces and, with writing on, push branches.

* **GitHub:** a repository that exists only for this (for example `<your-org>/repolens-sandbox`), with a `README.md`,
  one or two pull requests and a workflow that has run at least once. Make a fine-grained token for that repository
  alone: Contents and Pull requests read (read and write if writing is on), Actions and Metadata read.
* **Jira:** a free Jira Cloud site or a project on a test instance, with one issue whose key you set as
  `REPOLENS_IT_JIRA_ISSUE`. Use an API token of an account that can only browse that project.
* **Kubernetes:** the workflow below makes its own kind cluster each time, with throwaway secrets.

## In GitHub Actions

`.github/workflows/integration.yml` runs by hand (Actions, integration, Run workflow) and weekly. It has two jobs:

* **GitHub and Jira sandboxes** reads the repository secrets `REPOLENS_IT_GITHUB_TOKEN` and `REPOLENS_IT_JIRA_TOKEN`,
  and the repository variables `REPOLENS_IT_GITHUB_REPO`, `REPOLENS_IT_GITHUB_WRITE`, `REPOLENS_IT_JIRA_URL`,
  `REPOLENS_IT_JIRA_DEPLOYMENT`, `REPOLENS_IT_JIRA_EMAIL` and `REPOLENS_IT_JIRA_ISSUE` (Settings, Secrets and variables,
  Actions). Without them the job passes and lists what it skipped.
* **Kubernetes manifests in a kind cluster** builds both images, loads them into a new kind cluster, installs
  `deploy/overlays/kind` (the base manifests with those images) with generated secrets, and runs the running-RepoLens
  tests through a port-forward to the web service. `REPOLENS_IT_GIT_URL` defaults to a tiny public repository.

Secrets are never given to workflows started by pull requests from forks, which is one more reason this workflow does
not run on pull requests.
