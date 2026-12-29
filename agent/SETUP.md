# Agent setup

## Tools
- Agent and model: Claude Code with Claude Opus 5.6, which wrote the code. A separate Claude chat helped with
  planning and checking, see [AI_USE.md](../AI_USE.md).
- Editor: VS Code
- Python version: 3.13.18 where the agent ran the code.

## Recreate the environment
Exact commands, from a fresh clone:

```bash
python -m pip install -r requirements.txt pytest
python -m pip install numpy scipy    # optional, only for compare_matching.py and failure_cases.py
```

Clone with git instead of downloading a ZIP, because `failure_cases.py` needs the git history.

## Agent instructions and config
Each file is where the agent reads it.

| file | what it tells the agent |
|---|---|
| [`CLAUDE.md`](../CLAUDE.md) | The goal, the hard rules, the design decisions, and how rooms, doorways, objects and bad input must behave |

It is the only agent instruction or config file in this repository. The milestone prompts were given in the
conversation and belong in the logs.

## Logs
In [`agent/logs/`](logs/), with a note at the top of each file on what was left out:

- [`2026-12-28_claude_code.md`](logs/2026-12-28_claude_code.md): the coding session, with every command and output
- [`2026-12-28_project_chat.md`](logs/2026-12-28_project_chat.md): the project chat, where the milestones were given
- [`2026-12-29_claude-code-chat.md`](logs/2026-12-29_claude-code-chat.md): a copy of the later part of the project
  chat, taken from the page
- [`2026-12-29_claude-chat-part-2.md`](logs/2026-12-29_claude-chat-part-2.md): the separate Claude chat, copied from
  the page. It starts partway through, and part 1 is not added yet. Sanjay's messages asking it to write the prompts were removed, and each
  place is marked.
