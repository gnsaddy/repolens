# Agent personas

Ask a specialist to read your code and report what it finds. Nothing is run.

* **Where:** **Agent personas** in the sidebar.
* **Who:** members and admins ask. Viewers read reviews that were shared.
* **Language model:** needed. One call for each review.

## The specialists

| Specialist | A review looks for | It can also write |
|---|---|---|
| **Security auditor** | Ways the code could be attacked | A threat model |
| **Test engineer** | Behaviour with no test, with suggested tests | A test plan |
| **Architect** | Wrong direction dependencies, cycles, leaking internals, use by other repositories | A design overview |
| **Developer** | Logic errors, unhandled errors, races, changes that break callers | A code walkthrough |
| **Dependency reviewer** | Supply chain risk in dependency and build files | Review only |
| **Documentation checker** | Places where the docs and the code disagree | Review only |

## Ask for a review

1. Under **New review**, pick a specialist. Its full description appears below the choices.
2. Where offered, choose findings or the written overview.
3. Choose the repository and say what to look at, using names from the code. An overview may be left blank to describe the whole repository.
4. Press **Ask**.

## Read the result

* **Findings** come first, each with the file, line and quoted code. A finding whose quote is not really in the file is dropped, and the page says how many.
* **What it saw** lists the files read, whole or in parts. If nothing matched your words, it reads the repository's main files and says so.
* **No findings does not mean there is nothing to find.** A finding is a lead to check.
* An overview has two documents, the parts and flows with their files, and a diagram as Mermaid text to paste into a viewer.

## Past reviews

* **Reviews** has one entry for each thing asked of a repository. Each specialist shows its newest result that finished, says if a later try failed, and keeps older ones under **Show N earlier tries**. The list covers the latest 50 runs.
* **Failed** lists only what failed on its latest try, with the reason and **Try again**. For an older failed overview the page may ask which kind to run.
* A review the [agent](agent.md) made from a pull request is retried from the agent's **Recent runs** with **Review again**, because only the agent has the pull request's files.
* A review is **private to you** until you share it.
* Reviews are deleted after 180 days (`REPOLENS_RETENTION_DRAFTS_DAYS`; 0 keeps them until you delete them).

## Limits

* The Dependency reviewer cannot look up security advisories, so it does not claim a known vulnerability it cannot be sure of.
* Large files are read in parts. The model reads the indexed commit, not your working copy.
