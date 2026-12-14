# Settings

Connections, the language model, your team's guidance, quality checks, access tokens and people.

* **Where:** **Settings** in the sidebar.
* **Who:** everyone can open it. Most changes need an admin.

| Tab | What you do there |
|---|---|
| **Integrations** | Connect GitHub, Bitbucket, Jira and Confluence. Test before saving; see which account is connected. Slack, Notion, Google Docs and SharePoint are connected in [Wiki → Sources](wiki.md) |
| **AI & search** | [Language models](language-models.md), routing, what leaves the server, the search model and investigation options |
| **Skills** | Teach the model how your team works |
| **Quality** | Saved questions you run again after changes |
| **MCP & tokens** | Tokens for your [editor and pull requests](editor-and-pull-requests.md) |
| **People** | [Invite people and help them sign in](people-and-access.md) (admins) |

## Skills

A skill is guidance your team writes, such as "every endpoint checks permission first" or how a runbook should look.

1. Create one, or upload a `SKILL.md`. Give it a name and say **when it should apply**. You can limit it to kinds of task or to one repository.
2. A member's skill waits for an admin. An admin's own is active at once.
3. When a question fits, the best one or two are added, and the answer ends with **Guidance applied**.

Skills are private to your organisation. A skill is guidance, not permission: it cannot change the safety rules. Up to 50 skills of 8,000 characters each.

## Quality

Save questions your team expects to be answered well. Add them here or use **Save as a test** under an answer in [Ask](ask.md). Each can name the **files** a good answer must use and **words** it must contain.

| Run | Checks | Cost |
|---|---|---|
| **Retrieval only** | The search finds the expected files | Free |
| **Full** | Also the written answer and its words | One model call for each question, up to 20 |

You see the pass rate, what got better and worse, and a banner when something answers depend on has changed. After indexing that changed something, a free run starts by itself.
