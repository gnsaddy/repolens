# Your editor and pull requests

Use what RepoLens knows outside the web page.

## In your editor (MCP)

1. **Settings → MCP & tokens:** create a token. Choose **read**, or read and start investigations. It expires and you can revoke it.
2. Copy the snippet the page shows for your editor. For Claude Code it has this form:

   ```bash
   claude mcp add --transport http repolens https://<your-server>/api/mcp --header "Authorization: Bearer rlp_…"
   ```

   Cursor takes a `url` and `headers` entry, and Claude Desktop uses the bridge shown on the page.
3. Your editor can now use: `search`, `ask`, `find_symbol`, `symbol_brief`, `read_wiki_page`, `who_to_ask`, `change_risk`, `get_investigation`, the graph tools, and `investigate` (write tokens only).

A token sees only what its owner can see. Treat it like a password and never commit it.

## On every pull request (GitHub Action)

The Action adds one comment, updated as the pull request changes: the risk score and reasons, who knows the code, the tests that cover it, what else uses it and the documents that describe it. It sends your server **file names and line counts, not code**. On public repositories the comment is deliberately limited.

Set it up in five minutes with [the GitHub Action guide](../github-action.md). Your server must be reachable from GitHub's runners.

This is different from the [agent](agent.md): the Action reports change risk and uses no language model, while the agent asks a model to review the code and waits for your approval before posting.
