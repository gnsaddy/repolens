# GitHub and Bitbucket

Browse what your connection can see, and add repositories from there.

* **Where:** **GitHub** and **Bitbucket** in the sidebar.
* **Who:** admins connect, under [Settings](settings.md). Members and admins add repositories.
* **Language model:** not used.

## Connect

| Service | How |
|---|---|
| GitHub | A personal access token, or sign in with a device code |
| Bitbucket Cloud | An app password with your username, or an access token. Enter your workspace slug |
| Bitbucket Server or Data Center | A personal access token and the server's address |

Press **Test connection** before saving. Use the smallest access that does the job:

| You want | GitHub permission |
|---|---|
| Browse and index private code | Read contents |
| [Investigate CI runs](agent.md) | Read Actions |
| Post an approved agent comment | Write pull requests |
| Open an approved draft pull request with a fix | Write contents and pull requests |

## Use the pages

Search the list, open a repository to see its **pull requests**, **issues** (GitHub only) and **branches**, and press **Add to RepoLens**. Nothing is imported until you do.

## Limits

* A repository your token cannot see is simply not listed.
* Bitbucket support has been tested only against fake servers, not a real account.
* GitLab has no browse page. Add a GitLab repository by its git address.
