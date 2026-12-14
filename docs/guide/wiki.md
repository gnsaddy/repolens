# DeepMind Wiki

All your documentation in one connected place, linked to the code it describes.

* **Where:** **DeepMind Wiki** in the sidebar. A number beside it counts pages that may be out of date.
* **Who:** everyone reads. Members and admins edit and propose. Admins connect outside sources and publish approved edits.
* **Language model:** optional.

## The tabs

| Tab | What is there |
|---|---|
| **Browse** | The page tree, search by meaning, outline, links to and from each page, related pages and the code it describes. **New page** and edit for pages in document collections |
| **Ask** | Questions with sources. Tick **Documents only** to leave code out |
| **Code atlas** | Each repository's modules, and how much of each the wiki explains |
| **Concepts** | Terms that come up across pages, where they are defined and mentioned |
| **Health** | Orphan pages, broken links, stale and near duplicate pages, public code with no documentation, references to code that no longer exists |
| **Drift** | Pages that describe code that changed |
| **Proposals** | Drafted edits waiting for a person |
| **Sources** | Connected places the pages come from |

## Add documentation

Under **Sources** you can upload or paste text, import a public web page, or connect **Confluence**, **Jira** tickets, **Slack** channels (or a Slack export), **Notion**, **Google Docs** and **SharePoint or OneDrive**. Connected sources are admin only, start with restricted visibility, mask secrets before saving, and can sync from hourly to weekly.

## Keep pages honest

1. After an index, **Drift** lists pages that name code that changed, and why: the changed lines, the sentence that mentions them and the commits.
2. **Draft an update** creates a proposal. With a model it writes the text; without one it adds a review note.
3. Under **Proposals**, read the diff, **Edit first** if needed, then approve or **Reject**. Nothing is written until you approve.
4. If the page needs no change, **Mark reviewed**.

Pages synced from Confluence are never overwritten: approval can only add a comment there. Pages that live in a code repository are changed with your own pull request.

From a confirmed [investigation](investigations.md), **Draft a runbook** creates a page the same way. The [agent](agent.md) can draft updates for stale pages by itself.

## Limits

Drift only sees pages that name code by identifier or file path. It is a hint, not proof that a page is wrong or right.
