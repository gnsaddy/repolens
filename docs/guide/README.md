# RepoLens user guide

One page for each feature, in the order of the sidebar. Each page says where it is, who can use it, whether it needs a language model, how to use it and what it does not do.

For how it is built see [architecture](../architecture.md), for running a server [operations](../operations.md), and for every detail and limit the [feature reference](../features.md).

## Start here

1. [Try it in five minutes](../quickstart.md) with the sample repository, or start the app with the [Quick start](../../README.md#quick-start).
2. [Add your repository](repositories.md) and wait until it says it is ready.
3. [Ask a question](ask.md) about it.
4. Optional: [connect a language model](language-models.md) for written answers, reviews and drafts.

The Dashboard shows the same steps as a checklist and marks the next one.

## Work

| Page | What it does | Language model |
|---|---|---|
| [Ask](ask.md) | Chat about your code and documents, with sources | Optional. Without one you get the matching passages |
| [Investigations](investigations.md) | Finds the likely cause of a bug and shows the evidence | Optional |
| [Agent](agent.md) | Starts work by itself when something happens on GitHub, and only drafts | Needed for pull request reviews |
| [Build a feature](build-a-feature.md) | Drafts a code change, tests and pull request text for you to review | Needed |
| [Agent personas](agent-personas.md) | A specialist reviews your code from one point of view | Needed |
| [Change Risk](change-risk.md) | Scores a change before it merges | Not used |

## Knowledge

| Page | What it does |
|---|---|
| [Knowledge](knowledge.md) | Search, the code graph, documents, inventories and remembered answers |
| [DeepMind Wiki](wiki.md) | All documentation in one place, linked to the code, with stale page alerts |
| [Graph](graph.md) | How several repositories depend on each other |
| [Ownership](ownership.md) | Who to ask about a piece of code |

## Sources

| Page | What it does |
|---|---|
| [Repositories](repositories.md) | Add, index, search and measure repositories |
| [GitHub and Bitbucket](github-and-bitbucket.md) | Browse what your token can see and add it |
| [Jira](jira.md) | Read, compare and investigate tickets |

## Monitor and manage

| Page | What it does |
|---|---|
| [Dashboard and Insights](dashboard-and-insights.md) | What needs attention, what was used, and whether RepoLens is healthy |
| [Token usage](token-usage.md) | What model calls cost, and budgets |
| [Audit log](audit-log.md) | Who did what, and what was refused |
| [Settings](settings.md) | Connections, skills, quality checks and access tokens |
| [Language models](language-models.md) | Hosted and local models, routing and what leaves your server |
| [People and access](people-and-access.md) | Roles, invitations, sign in and your profile |
| [Your editor and pull requests](editor-and-pull-requests.md) | MCP tools for your editor and the GitHub Action |

## Words you will see

| Word | Meaning |
|---|---|
| **Index** | What RepoLens reads from a repository or a document so it can be searched. Answers describe the indexed commit, not unsaved work on your computer. |
| **Source** | A numbered piece of your code or documents behind a statement, such as `[S1]`. |
| **Draft** | Text that waits for a person. Nothing is applied until someone acts. |
| **Fact, inferred, uncertain** | How far a link in a graph can be trusted: found directly, worked out from clues, or a weak guess. |
| **Confidence** | How strongly the evidence supports a likely cause. It is not a probability, and a cause stays unconfirmed until a person confirms it. |
| **Tokens** | The unit a language model provider counts and charges. |

## Two rules that hold everywhere

* **You decide.** RepoLens reads, searches and drafts. It never merges. The few actions that write to another service (posting a comment, opening a draft pull request, publishing to Jira or Confluence) each need a person's approval.
* **It says when it does not know.** If a model call fails, the page says what failed. A review with no findings, or a draft with no errors, is not proof that the code works.
