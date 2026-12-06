# Agent

The agent starts work by itself when something happens on GitHub. It only drafts: you decide what is used or posted.

* **Where:** **Agent** in the sidebar.
* **Who:** admins only. It runs as the admin who saved the rule, with that person's access, and stops if they are no longer an admin.
* **Language model:** needed for pull request reviews and for answering comment questions.

## The page

| Tab | What is there |
|---|---|
| **Inbox** | Drafts waiting for you, comments you posted, and archived items |
| **Pull requests** | The switches for reviewing pull requests |
| **CI failures** | The switches for investigating failed runs |
| **Wiki pages** | Drafts for stale pages, and the nightly watch |
| **Limits and GitHub** | Pause, daily token budget and the GitHub connection |

**How it works** explains the current tab. **Recent runs** shows what it did, why, and the buttons to try again.

Everything is off until you turn it on. Set the switches for **every repository** or for one. A tick or untick is saved at once, and a toast says what changed. Only the **At most N a day** number has its own **Save limit** button (or press Enter).

## Before you start

1. Add the repository **by its GitHub address** ([Repositories](repositories.md)).
2. Connect GitHub under [Settings](settings.md). Posting comments needs write access to pull requests. Checking CI runs needs read access to Actions.
3. Choose whether you need a webhook:

| You want | Needs a webhook |
|---|---|
| Review a pull request after it is merged (**Review when merged**) | No |
| Investigate failed CI runs (**Check GitHub for failures**) | No |
| Review a pull request when it is opened | Yes |
| Review new commits too | Yes |
| Comment commands such as `/repolens review` | Yes |

Without a webhook, RepoLens asks GitHub about every minute while the server runs. Only things that happen **after** you turn a switch on are handled, and nothing older than seven days. This works on a laptop with no public address.

For a webhook, open **Limits and GitHub → Webhook setup steps**. The server must be reachable from GitHub. **Check the receiver** proves the secret works, not that GitHub can reach you.

## What it does

| When | Result |
|---|---|
| A pull request is opened or merged | The Developer and the Security auditor review up to ten changed files. The reviews appear under [Agent personas](agent-personas.md), and one draft comment waits in the Inbox |
| A CI run fails | Up to three failed job logs are read and up to three [investigations](investigations.md) start. For a pull request, a draft comment waits too |
| A wiki page describes code that changed | A page update is drafted for approval ([wiki](wiki.md)) |
| Every night | A plain list of pages stale for more than 14 days, at most weekly for each repository |
| `/repolens review` or `/repolens ask <question>` as the first line of a comment | Only from an owner, member or collaborator. The result is a draft |

## Post a comment

In the **Inbox**, open the draft, edit it if you like, and press **Post to the pull request**. A dialog asks first. This is the only way the agent writes to GitHub. A comment that starts with **Partial review** says which reviewer failed or which files were not read.

## Keep it under control

* **Daily limit** for each rule, and an optional **daily token budget** for all of them.
* **Pause** stops anything new from starting by itself.
* **Cancel** stops a run at its next step.
* **Try again** (failed), **Run anyway** (skipped by a limit or branch) and **Review again** are under **Recent runs**. The list covers the latest 30 runs.
* Every run keeps **Why it ran, and what it did**, and starts are written to the [audit log](audit-log.md).

## If nothing happens

1. Is the switch on **and saved**? Is the agent paused, or the limit or budget used up? A banner above the tabs says so.
2. Did the event happen after you turned the switch on?
3. Without a webhook: look at when GitHub was last asked, shown on the card, and any error beside it.
4. With a webhook: look at the latest delivery under **Limits and GitHub**.
5. Is the run listed as **skipped** under Recent runs? It says why.
6. A busy model (429 or 5xx) is tried again after 1, 5 and 15 minutes.

## Limits

It reviews at most ten changed text files of a pull request, never lock files or files that may hold secrets, and at most five reviews for one pull request. It posts no commit status. A finding is a lead to check, not proof.
