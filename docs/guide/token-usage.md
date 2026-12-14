# Token usage

See what language model calls used and cost.

* **Where:** **Token Usage** in the sidebar.
* **Who:** everyone in the workspace.

## What it shows

Choose a period to see totals and the change from the one before, tokens per day, and a breakdown **by model**, **by agent** and **by workflow**, with the cost for each successful root cause analysis and an estimate of the tokens that were avoided.

Counts come from the provider where it reports them and are estimated otherwise. Costs use a price table, so treat them as a guide and trust your provider's bill. A local model with no price counts as free.

## Set a spending limit

The person who runs the server can set `REPOLENS_DAILY_BUDGET_USD` and `REPOLENS_MONTHLY_BUDGET_USD` (0 means no limit). When a budget is used up, optional model calls stop. As the monthly budget runs low, routing moves to the cheapest tier. The page shows the budgets that are set. There is no screen to change them.

The [agent](agent.md) also has its own daily **token** budget, set on its **Limits and GitHub** tab.

## Use fewer tokens

* Leave **savings mode** on ([language models](language-models.md)).
* Repeated questions are answered from memory with no model call.
* Retrieval only quality checks and **Measure** use no tokens.
