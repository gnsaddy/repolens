# Each action the agent takes is scored for risk

### Security
- Every action the agent can take is scored from 0 to 100 on how sensitive the files it touches are, how far it reaches and how hard it is to undo. It is then allowed, sent to a person for approval, or blocked. An action that is not on the list is blocked.
- An investigation that looks further can no longer open a file that holds secrets, such as `.env` or a private key.
- A pull request comment whose text looks like it holds a secret, including one an admin edited, cannot be posted. A fix that adds a secret or changes a file that holds secrets cannot be opened.
- A fix that is sensitive, or goes to a public repository, now needs an admin to open it. Ordinary fixes still need only a member.

### Added
- The Inbox (`GET /api/automations/inbox`) and each fix show `risk`: the score, the decision, who may approve it and the reasons. A review run's trace says what its comment would need. Each decision on a comment or fix is in the audit log as `agent.pull_request.comment` or `agent.pull_request.open`.

### Upgrade notes
- No migration. Fixes drafted before this change get their risk when they are decided.
