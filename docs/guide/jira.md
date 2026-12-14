# Jira

Read tickets, find what several have in common and investigate their causes in your code.

* **Where:** **Jira** in the sidebar.
* **Who:** an admin connects Jira Cloud (email and API token) or Data Center (personal access token) under [Settings](settings.md). Members and admins read, analyse and investigate.
* **Language model:** optional.

## Use it

1. Filter by project, type, status, assignee and text. The query is built for you, and you can edit the JQL.
2. Open a ticket to read it with its comments, and run an **analysis**: error messages, stack frames, files and symbols, what was tried, proposed causes, fixes and open questions.
3. Tick up to ten tickets and choose **Analyse together** to see what they share and which look like duplicates, or **Investigate all** to start one [investigation](investigations.md) for each.

A ticket that already has an investigation keeps it.

## Use tickets as history

**Import these as searchable history** turns the tickets of a query into [wiki](wiki.md) pages, so "has this broken before?" can be answered.

## Publish back

From a reviewed investigation you can post the report as a comment on a ticket. It is a separate, approved step, and the page says when publishing is switched off. RepoLens does not change ticket fields or move tickets.

## Limits

Jira support is tested against fake servers more than real ones. Check the first published comment.
