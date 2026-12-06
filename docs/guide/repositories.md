# Repositories

Add the code RepoLens should know, keep it indexed and search it.

* **Where:** **Repositories** in the sidebar.
* **Who:** everyone reads what they are allowed to see. Members and admins add, index and measure. Admins delete, control access and manage disk space.
* **Language model:** not used.

## Add a repository

1. Under **Add repository**, choose the source:
   * **Git URL (https/ssh).** For a private GitHub repository, connect GitHub under [Settings](settings.md) first. Never put a password or token in the address. The [agent](agent.md) needs repositories added this way.
   * **Local path (server).** A folder the **server** can read. In Docker, put it in `./data/local-repos`, which appears as `/mnt/repos`. It is read in place and never changed.
2. Optional: **Choose branches**. Each branch is indexed separately (up to 8) and shares one copy on disk.
3. Press **Add & index** and wait until it is ready.

You can also add from the [GitHub or Bitbucket](github-and-bitbucket.md) pages.

## Keeping it current

* **Reindex** reads what changed.
* Once a day RepoLens checks whether each repository changed and indexes those that did, and those that failed. A GitHub push webhook indexes at once.
* A failure that can pass, such as a timeout, is tried again after 1 and 5 minutes. A wrong address or password is not. The card shows the real reason and when it was last checked.

## On each repository

| Action | What it does |
|---|---|
| Search | Find files and symbols, or ask about the code |
| **Files** and **Recent commits** | Browse what is indexed |
| **Sync PRs** | Bring in pull requests from GitHub |
| **Measure** | Tests search on your own past bug fixes: were the changed files in the top 1, 3 or 5 suggestions? No model, and nothing leaves the server |
| Access (admins) | Restrict a repository to chosen people. Others cannot see it anywhere in RepoLens |
| Clone storage (admins) | Sizes and cleanup. Unused copies are removed after 30 days; the index stays |

## What is indexed

Code (Python, JavaScript, TypeScript, Go, Java and more), documentation, configuration and deployment files, and commit history. Real `.env` files, keys and certificates are never indexed, and secrets found in other files are masked.

## Limits

A large repository takes a while the first time, mostly to download. See [how long indexing takes](../operations.md#how-long-indexing-takes).
