# Build a feature

Say what you want to build. The model drafts a plan, the code change, tests and pull request text for you to review. A draft is **text only**: nothing is applied, branched, pushed or run.

* **Where:** **Build a feature** in the sidebar.
* **Who:** members and admins draft. Viewers read drafts that were shared.
* **Language model:** needed.

## Draft a feature

1. Under **New feature**, say what should change. Use names from your code, so the right files are found.

   > Add a percentage discount to `compute_total`, reject values above 100, and add tests.

2. Choose the **repository**.
3. Optional: under **Also read other repositories**, choose up to four. The model reads them and can never change them. Each adds up to about 3k tokens.
4. Press **Draft the feature**. It uses the model once, usually 5 to 15 thousand tokens, and can take a minute or more.

## Review the draft

The top line says whether the checks found errors. "No errors found" still means **it has not been run**.

| Part | What to look for |
|---|---|
| **Plan** | Is this what you meant? Check the edge cases, and what must change in other repositories |
| **Code change** | The diff, with added and removed lines coloured. **Copy diff** |
| **Checks** | Problems found by reading: Python syntax, missing error handling, changed signatures with their callers, functions with no new test, risky commands and size |
| **What it affects** | Code in other repositories that depends on the files, and what the model was told about them |
| **Pull request text** | A title and description to paste |

**Then:** copy the diff into a branch of your own, apply it and run your tests.

The commit it was written against, the model and the tokens are under **Details**.

## Drafts, failures and sharing

* **Drafts** lists what was made, newest first.
* **Failed** appears when something failed. It shows why, what you asked, and **Try again** with the same settings. Trying again spends tokens. If the reason is that no code matched, reword the request with names from the code instead.
* Asking for the same thing again on the same code shows your earlier draft at no cost. **Draft again anyway** asks the model afresh.
* A draft is **private to you**, even from admins, until you press **Share with workspace**.
* Drafts are working copies. They are deleted after 180 days (the server setting `REPOLENS_RETENTION_DRAFTS_DAYS`; 0 keeps them until you delete them), so copy what you want to keep.

## Limits

* The model sees the files that best match (up to 5) and a list of other paths, from the indexed commit.
* At most 12 edits and 8 new files, and no more than 700 changed lines.
* It never changes build, deployment, CI, dependency or secrets files, and a new file never replaces an existing one.
* Languages other than Python are checked only for size, risky calls and tests.
