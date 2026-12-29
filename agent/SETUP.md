# Agent setup

## Tools
- Agent and model: Claude Code with Claude Opus 5.6, which wrote the code. A separate Claude chat helped with
  planning and checking, see [AI_USE.md](../AI_USE.md).
- Editor and extensions: TODO
- Python version: 3.13.18 where the agent ran the code. TODO: the version on your own computer.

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
conversation and belong in the logs. TODO: add any other instructions or settings you used.

## Logs
TODO: export the raw logs of every session into `agent/logs/`. The folder has only the kit's README so far.

## Screen recording
TODO
