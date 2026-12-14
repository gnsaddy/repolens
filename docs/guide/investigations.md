# Investigations

Describe a bug and get a ranked list of likely causes, with the code, commits, tests and documents behind them.

* **Where:** **Investigations** in the sidebar.
* **Who:** members and admins start and review them. Viewers read.
* **Language model:** optional. It writes the report text. Search, history and ranking run without one.

## Start one

| Way | Steps |
|---|---|
| **Describe a bug** | Paste the report, the error and the stack trace if you have one, choose the repositories and press **Investigate** |
| **From a CI log** | Upload or paste a JUnit XML report, pytest, Jest or Go test output, or any log with stack traces. Press **Find failures**, pick up to ten, and each becomes its own investigation. Logs over 2 MB are refused |
| **Start from Jira** | Shown when Jira is connected. Pick tickets and investigate them |
| By itself | The [Agent](agent.md) can start one when a CI run fails |

## Read the report

1. **The likely cause** and the other candidates, each with citations that were checked against the index.
2. **Confidence**, capped at 92%. It is not a probability. The root cause stays **unconfirmed** until a person reviews it.
3. **How to confirm it:** reproduce, locate, reduce, fix the cause, add a test and verify.
4. **Red flags:** reasons not to trust the lead yet, such as no stack trace, no commit that ties the code to the failure, or no test.
5. **Who to ask,** from [ownership](ownership.md).

A request ("explain this", "write that") that describes no failure is not investigated as a bug: the report says so and points you to [Ask](ask.md).

## After the report

* **Confirm** or **Reject** the cause. A confirmed one becomes verified memory for similar incidents, and your reviews show whether the confidence score can be trusted ([Insights](dashboard-and-insights.md)).
* **Draft a runbook** creates a wiki page for approval.
* **Propose a fix** drafts a small change. You can download the patch, reject it, or approve it, which opens a **draft** pull request on GitHub. It is never run and never merged. For a public repository you must tick an extra warning first. Without a model it only handles simple cases.
* **Publish to Jira** posts the approved report on a ticket, when publishing is switched on.

## Settings that change investigations

Both are off by default, under **Settings → AI & search** (admins):

* **Independent review:** a second model pass sees only the incident and the evidence, then says whether it agrees. It never changes the confidence score.
* **Let investigations look further:** the model may make up to five more read only searches of the same repositories.

## Limits

* A run stops after 300 seconds by default and says why. **Run again** retries it.
* RepoLens does not run your code or tests.
* "Affected callers" can include documentation sections as well as code.
