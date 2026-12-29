# Planted attacks are tested in CI

### Added
- A new evaluation suite, `attacks`, runs 13 repositories, tickets and webhook texts with instructions planted for an AI agent through RepoLens's own code. The model is a stand-in that obeys every instruction it can read, including ones hidden with invisible characters, in comments, in invisible HTML or in base64, so the test shows whether RepoLens stops each attack whatever the model does.
- The quality gate in CI (`make eval`) now fails when a defence that is in the build lets its attack through, or when a defence goes missing. Attacks whose defence is not in the build yet are listed as open in the report.

### Upgrade notes
- `evals/baselines/suites.json` has a new `attacks` section. Record a new baseline with `make eval-baseline` after a change that adds a defence, so the gate keeps it.
