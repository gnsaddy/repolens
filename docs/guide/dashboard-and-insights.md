# Dashboard and Insights

What needs attention, what has been used, and whether RepoLens is doing its own housekeeping.

* **Where:** **Dashboard** and **Insights** in the sidebar.
* **Who:** everyone. Admins also see activity, the agent, server load and health.
* **Language model:** not used.

## Dashboard

Open it first.

* **Getting started:** a checklist for a new workspace. It marks the next step and disappears when the required ones are done.
* **Needs attention:** failed indexing or investigations, wiki pages that may be out of date, edits waiting for review and weak or unconfirmed investigations. Each line links to the place to act.
* Trends: investigations, AI use and savings, how helpful people found answers, and what the knowledge base holds.
* Admins: an **Agent** card and recent activity.

## Insights

| Section | The question it answers |
|---|---|
| AI use and savings | Which models did the work, and what did routing and memory avoid? |
| Answer quality | What share of rated answers were helpful? Admins can export rated questions |
| Can the confidence score be trusted? | For investigations people confirmed or rejected, how often was each band right? With fewer than 20 reviews it says how many are missing |
| Work done, knowledge base, team | What is indexed and who is active |
| **RepoLens health** (admins) | Is each background job fine, waiting, late or failing? Did the last quality check pass? Is the agent stuck? |
| Server load (admins) | CPU, memory, network, requests and response times |

For alerts and outside dashboards, see [monitoring RepoLens](../operations.md#monitoring-repolens).
