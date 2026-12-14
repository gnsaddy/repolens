# Language models

RepoLens works without a model. Connect one for written answers, reviews and drafts.

* **Where:** **Settings → AI & search**.
* **Who:** admins.

## Without and with a model

| Works without a model | Needs a model |
|---|---|
| Indexing, search, the graphs, ownership, change risk, inventories, investigations with ranked evidence | Written answers, pull request reviews, agent personas, Build a feature |

If a model call fails, the page says what failed. Loose passages are never shown as a written answer.

## Connect one

1. Choose a provider: **Anthropic Claude**, **Google Gemini**, an **OpenAI compatible** service, or a **local model**.
2. Paste the key and **Test connection**. Nothing is saved yet.
3. Choose a model from the list, **Test** it, then **Save**.

A saved key is only ever sent to the server it was saved for. If you change the address, enter the key again. Google may use requests on Gemini's free tier to improve its products, so do not use that tier for private code.

## A model on your own hardware

Choose **Local model**, then **Ollama** (`http://localhost:11434/v1`), **LM Studio** (`http://localhost:1234/v1`) or another address. No key is needed unless your server asks. Download the model in that server first.

* In Docker, `localhost` means the container. Use `host.docker.internal`.
* The test warns if the server reads less than a long prompt. A context of 16,000 tokens or more is a sensible start.
* Local models have not yet been tried against a real Ollama or LM Studio by this project.

See [models on your own hardware](../operations.md#models-on-your-own-hardware).

## Several models

Under **Models and routing**, connect more than one and mark each **light**, **standard** or **strong**. Each task starts at a suitable tier and moves up for hard cases. **Savings mode**, on by default, sends plain tasks one tier down. If a model fails, the next one answers, and every answer records which model wrote it.

## What leaves your server

The panel at the top of this tab lists every service data goes to, what is sent and whether it stays on your machine. A new install says **Nothing leaves**.

## The search model

Search by meaning uses its own model, built in and offline by default. Under **Local search model** you can choose one on your own server: list and test it, **compare** it on your repository's past bug fixes, then switch. Search keeps working on the old one until the new vectors are ready. This is not the model that writes answers, and it is available only on a server with one workspace.
