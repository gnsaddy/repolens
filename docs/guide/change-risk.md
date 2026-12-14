# Change Risk

Score a change before it merges, with the reasons, what it reaches and the tests to run.

* **Where:** **Change Risk** in the sidebar.
* **Who:** members and admins assess. Viewers read.
* **Language model:** not used.

## Use it

1. Choose the repository.
2. Choose what to assess: a **Commit**, a **Branch** range before it merges, or a list of **Files**.
3. Press **Assess risk**.

Synced pull requests are also assessed when GitHub's webhook delivers them. The result is kept under **Saved assessments**.

## Read the score

The score runs from 0 to 100 and is built from seven signals. **Why this score** shows the evidence for each:

| Signal | The question behind it |
|---|---|
| Change size | How much changes? |
| Dependency centrality | How much depends on the changed code? |
| Public interfaces | Does a public signature or route change? |
| Historical defects | Have changes here needed fixes before? |
| Test coverage gap | Do any tests call the changed code? This is read from the code, not measured line coverage |
| Sensitive areas | Does it touch areas such as sign in, payments or configuration? |
| Similar past changes | What happened last time? |

Below it are the **blast radius** (the changed symbols and what depends on them, including other repositories), the **tests to run** and the **documents to update**.

## On every pull request

The [GitHub Action](editor-and-pull-requests.md) puts the score and its reasons in one comment on each pull request.

## Limits

The score is a transparent guide, not a prediction. It has not been calibrated against real incidents. A low score is not permission to skip review.
