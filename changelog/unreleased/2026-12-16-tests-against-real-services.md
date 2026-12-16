# Tests against real services, off by default

### Added
- `backend/tests/integration`: tests against a real GitHub sandbox repository, a real Jira sandbox site and a running RepoLens. They are skipped unless `REPOLENS_IT=1` is set, and each one is skipped with the names of the settings it lacks, so the normal suite still needs no network and no secret. Writing to GitHub (a draft pull request on a throwaway branch) needs `REPOLENS_IT_GITHUB_WRITE=1` as well.
- `.github/workflows/integration.yml`, run by hand or weekly, never on a pull request: one job runs the GitHub and Jira tests with repository secrets, the other installs the Kubernetes manifests in a kind cluster (`deploy/overlays/kind`) and tests the running install.
- `docs/integration-tests.md`: the variables, the sandboxes to set up and the workflow.
