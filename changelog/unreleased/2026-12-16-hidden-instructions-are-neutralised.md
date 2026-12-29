# Hidden instructions in repos, tickets and webhooks are neutralised

### Security
- Text that a person reading a file, ticket or pull request would not see, but a model would, is replaced with a short visible marker before it reaches a model, and before indexed code, commit messages, diffs, pull request text and synced documents are stored. This covers zero-width and other invisible characters, characters that reorder how text is displayed (the "Trojan Source" trick), Unicode tag characters, and HTML comments, Markdown comments, invisible HTML elements and base64 text that read like instructions to an AI tool.
- Ordinary text is left alone: emoji, Persian and Indic words that need joiners, right-to-left marks in RTL prose, a byte-order mark at the start of a file, and comments or base64 that do not read like instructions. Text anyone can see is still sent as quoted, untrusted data as before.
- Only what was hidden is taken out. A comment that is opened in one passage of a prompt and closed in another, or never, does not take the evidence and the question between them with it.
- The server log names the files where markers were added, and the agent and kinds of hidden text found in a prompt, without the hidden text itself.

### Upgrade notes
- Already indexed code keeps its old stored text until the next index of that repository; prompts are cleaned either way.
