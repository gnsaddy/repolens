# AI agent setup files in indexed repositories are scanned

### Security
- Each index of a repository now checks its AI agent setup files: `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, Cursor and Windsurf rules, Copilot instructions, `.claude/` agents, commands, skills and settings, `.mcp.json` and the other MCP server files, and agent hook scripts. It looks for written-in secrets, permissions that let an agent run anything without asking, hooks that pipe a download into a shell, send data out or delete files, MCP servers reached over plain HTTP or started from an unpinned package or image, and instructions planted for an agent, including ones hidden with invisible characters or in HTML comments.
- The result is at `GET /api/repositories/{id}/agent-setup`. Each finding names the file, line and rule, and says how to fix it; secrets in a finding are masked.
- The security auditor persona is told what the scan found when it reviews that repository, and a change to an agent setup file counts as touching a sensitive area in the change-risk score.
- A rule against something, such as "Never run `git push --force`", is not reported.
- The rules are RepoLens's own, written for this check. The idea follows AgentShield's agent-config scanner; no code or rule text was copied from it.

### Upgrade notes
- A repository is scanned the next time it is indexed. The scan is advisory: if it fails, the index still finishes and the server log says why.
