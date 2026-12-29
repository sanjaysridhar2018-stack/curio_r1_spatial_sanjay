# AI use



I used two separate Claude sessions: Claude Code wrote the project code, and a Claude chat helped me
plan, understand the ideas and check the code. The Claude Code logs are in
`agent/logs/`. Part 2 of the Claude chat's log is there too, but part 1 is
not added yet, and some of my messages in part 2 were removed and marked.

| agent and model | what I used it for | which files / parts |
|---|---|---|
| Claude Code (Claude Opus 5.6) | Writing the code and tests, one milestone at a time | `starter/world_model.py`, `tests/`, `outputs/` |
| Claude Code (Claude Opus 5.6) | Reviewing the rules in `CLAUDE.md` for conflicts before the object milestone | `CLAUDE.md` |
| Claude chat (Claude Opus 5.6) | Writing the milestone prompts and CLAUDE.md from the goal and milestones I gave it. I reviewed and sent them. | `CLAUDE.md`, the prompts in the logs |
| Claude chat (Claude Opus 5.6) | Checking each pushed milestone with separate tests, and explaining concepts (graphs, BFS, frames, Bayes filters, occupancy grids, ConceptGraphs) | No project files |
| Claude chat (Claude Opus 5.6) | Writing the greedy vs optimal matching comparison | `tests/compare_matching.py` |
| Claude chat (Claude Opus 5.6) | Drafting this page from what happened in the project | `AI_USE.md` |

The Claude chat also built its own trial version of the world model from the kit, to test the design
before I started. I was not given that code, and it is not in this repository.

## How I split the work before handing it to the agent

I gave the agent one milestone at a time, and it had to stop after each one:

1. Read the kit and plan, without writing code
2. Rooms, doorways and routes
3. Bad input, and several doorways between the same rooms
4. Object identity and matching
5. Missing sightings, moves and the remaining queries
6. Map pictures, my own scenarios, numbers, ablation and failure cases
7. Testing any missing edge cases(only important ones)

The rules in `CLAUDE.md` stayed the same between milestones unless I changed them: never read
`layouts/`, write failing tests first, never change an expected answer to make a test pass, and show
real output. After each push, I had the separate Claude chat run the code again with its own tests.

## Things the agents got wrong, and how they were caught

**1. An old observation moved the robot back (Claude Code).**
If an old frame arrived late, the model put the robot back in an earlier room. All 12 tests passed at
that point, because none of them covered it. I asked the Claude chat to verify the code, and it found this. Claude
Code added a test for it, and the model now ignores old frames.

**2. A locked door hid an open one (Claude Code).**
When two rooms shared two doorways, one locked and one open, `connection_between()` said the robot
could not pass. The route finder correctly said it could. I found this by asking claude chat to test an
edge case. It now returns the open doorway and lists them all.

**3. The rules contradicted each other (Claude chat).**
The object rules drafted in the chat had conflicts. For example, a half-hidden cup could have been
marked missing and then stored twice. Claude Code found this when it reviewed `CLAUDE.md` before
writing any object code, and the rules were corrected first.

**4. Greedy matching was described as good enough (Claude chat).**
The chat first told me that greedy matching rarely causes problems. I asked for a test. On the supplied
data it matched the optimal method on all 51 detections, but with two identical plants 0.6 m apart it
gave 19.8% wrong IDs, against 0% for optimal. I kept greedy and list this as a limitation. The numbers
come from `tests/compare_matching.py`.

**5. The cup's old relation disappeared (Claude Code).**
After the red cup moved to R3, `relation_between("cup", "saucer")` returned nothing, although they had
been next to each other at steps 6 and 7. One of the agent's own tests even expected the empty answer.
The Claude chat found this while checking the milestone. I asked Claude Code to return the old relation
as `contradicted`. 


## Mock models

None. The spatial track uses the supplied detections, and `world_model.py` does not call any AI model.
