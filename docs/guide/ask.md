# Ask

Chat about everything you can see: repositories, documents, the wiki and the graph. Each answer cites its sources.

* **Where:** **Ask** in the sidebar, or the floating **Ask** button on any other page.
* **Who:** everyone. Chats are private to you, even from admins.
* **Language model:** optional. Without one you get the best matching passages, labelled as extracted.

## Use it

1. Open **Ask** and choose a scope: one repository, one document collection, or all of them.
2. Type your question and send it. Names from your code help.
3. Open a source (`[S1]`) to see the file or page behind a statement.

Questions that work well:

| You want | Ask like this |
|---|---|
| A fact | "Where is the retry limit set?" |
| An explanation | "How does sign in work?" You get the steps in order, with the route, its handler and what it calls |
| Something written | "Write an endpoint that lists orders." It follows your code's conventions and marks what it assumed |
| A complete list | "List all the API endpoints", "which environment variables does it read?", "list the CLI commands", "which database tables are there?" These come from an exact inventory, not the top search results |

## What you can do with a chat

* **Edit a question.** Everything after it is removed and it is answered again.
* **Attach a `.txt` or `.log` file** to debug an error. Only these two types, up to 200,000 characters. Secrets are masked.
* **Allow fallback knowledge** to let the model answer from general knowledge when your sources do not. It is off for every new chat, needs a model, and those parts are marked **Not from your documents**. Your question and any attached file then go to the model provider even when nothing matched.
* **Save as a test** turns a good answer into a [quality check](settings.md#quality).
* Rename, search, archive or delete chats. The **Gaps** tab lists your questions that your sources could not answer, and **Draft a page** starts the missing document.

## Reading an answer

| Label | Meaning |
|---|---|
| AI answer | Written by the model from your sources |
| Extracted passages | Pieces of your sources, not a written answer |
| General knowledge | Not from your documents |
| No results | Nothing matched |
| **Check these names** | The answer names a file, route or function that RepoLens cannot find anywhere you can see |
| **AI unavailable** | The model call failed. The reason is shown, with **Try again** |
| **From memory** | The same question was answered before and nothing it used has changed. **Answer again with the model** asks afresh |

## Limits

* The list questions work by patterns. A route, variable or command created at run time is not seen. Repositories indexed before inventories existed need a **Reindex**.
* The model cannot draw pictures. Flowcharts come back as text.
* Citations show where a statement came from. Read the source before you rely on it.
