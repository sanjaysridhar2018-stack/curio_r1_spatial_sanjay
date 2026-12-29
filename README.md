# Curio Round 1, Track 3: spatial world model

A robot walks through a house it has never seen. From its partial observations, this model builds a map: which
rooms connect, which doorways are untried or locked, and where each object was last seen. When something
changes, the new belief replaces the old one and the old evidence stays in the history.

- **Track:** 3, spatial world model
- **Python:** 3.10 or newer, as the kit requires. Developed and tested with Python 3.13.18.
- **Working directory:** `round1/track3_spatial/`, for every run command below

| Read this | for |
|---|---|
| [writeup.md](round1/track3_spatial/writeup.md) | Design, results, ablation and failures |
| [DECISIONS.md](DECISIONS.md), [DEVLOG.md](DEVLOG.md) | Why it is built this way, and what happened each day |
| [AI_USE.md](AI_USE.md), [agent/SETUP.md](agent/SETUP.md), [CLAUDE.md](CLAUDE.md) | How AI was used, and the agent's rules |

## Install

Use `git clone`, not Download ZIP: `failure_cases.py` runs old versions of the code from the git history.

```bash
git clone https://github.com/sanjaysridhar2018-stack/curio_r1_spatial_sanjay.git
cd curio_r1_spatial_sanjay
python -m pip install -r requirements.txt pytest
```

`world_model.py` needs only the standard library. Pillow draws the maps, and pytest runs the tests.

## Run

```bash
cd round1/track3_spatial
python starter/run_demos.py     # the 8 demos, writes outputs/demo_*.json
python starter/draw_map.py      # writes outputs/map_first_10.png and outputs/map_final.png
python -m pytest tests          # all tests
python tests/evaluate.py        # writes outputs/results.json and results.md, the slowest command
```

The tests should end with `167 passed, 1 xfailed`. The expected failure is `long_noisy_run`, a known failure
that counts as failed in every number.

These print more detail:

```bash
python tests/show_objects.py    # one line per object, and the red cup's full record
python tests/scenarios.py       # the 12 scenarios, with each right answer and why
```

### Optional: numpy and scipy

Only `compare_matching.py` and `failure_cases.py` need them.

```bash
python -m pip install numpy scipy
python tests/compare_matching.py    # greedy against optimal matching
python tests/failure_cases.py       # writes outputs/failure_cases.md, needs the full git history
```

## Where things are

| Path in `round1/track3_spatial/` | What it is |
|---|---|
| `starter/world_model.py` | The world model |
| `starter/draw_map.py` | Draws what `get_map()` returns |
| `tests/test_*.py` | The tests |
| `tests/scenarios.py` | 12 whole robot runs with known answers |
| `tests/evaluate.py` | Computes every rate, with and without colour |
| `tests/failure_cases.py`, `tests/compare_matching.py` | Failure cases, and the matching comparison |
| `outputs/` | Everything the commands above write |

## Interface changes

No function was renamed or removed, and no field of `docs/interface_contract.md` was renamed or removed. These
are additions, or return shapes that the starter left open.

| Function | Input and output |
|---|---|
| `WorldModel(use_colour=True)` | New optional argument. `False` ignores colour in matching, for the ablation. |
| `update_world_model(observation)` | The detections must be inside the observation, under `detections`. Accepts `t` or `step`, and exits as `"N"` or `{"direction": "N", "doorway": true}`. Old, repeated or invalid frames are ignored and recorded, so use a new `WorldModel()` for each run. |
| `get_map()` | A dict: `step`, `current_room`, `rooms`, `doors`, `objects`, `inferred_rooms`, `changes`, `ignored`. |
| `get_spatial_context(location)` | A dict: `location`, `status`, `source`, `neighbours`, `unknown_exits`, `objects`, `relations`, and the extra `missing_objects`. A room that was never visited has the status `unknown` and no `source`. |
| `connection_between(a, b)` | A dict with `connected` and `passable`, each true, false or null. If there is a doorway: `door`, the best one, and `all_doors`. If not: `status`, `source` and `reason`. |
| `shortest_known_route(a, b)` | `{"rooms": [...], "directions": [...]}`, or null if no open route is known. |
| `reachable_rooms(start)` | A sorted list, without the start itself. |
| `unverified_connections()` | A list of doorways never walked through, with `state` and what was glimpsed. |
| `relation_between(a, b)` | Takes object IDs or labels. Returns `{"pairs": [...]}`, because a label can mean several objects. An old relation is returned as `contradicted`. |
| `last_seen(label, **attributes)` | A dict for the most recently seen match, or null. A cup also answers to "mug" if no object is labelled mug. |
| `promising_unexplored()` | A dict: `places`, `none_because`, and `recheck` with locked doorways and missing objects. |

Extra fields:
- **Doorways** have a `state` (`open`, `blocked` or `unknown`) besides the evidence `status`.
- **Objects** have `xy_count`, `confidence`, `source`, `relations_source` and `maybe_same_as` besides the
  starter's fields. IDs look like `cup_1`.

`requirements.txt` asks for Pillow 10.1 instead of 10.0, because the map script needs it for its text sizes.

## What is incomplete

- **Known failures:** `long_noisy_run` fails, and none of the six cases in
  [failure_cases.md](round1/track3_spatial/outputs/failure_cases.md) is fixed.
- **Not built:** `save()` and `load()` for keeping the map between runs, which the contract lists as optional
  for Round 2.
- **Not used:** text on signs is stored, but matching ignores it.
- **Not added yet:** the screen recording, and part 1 of the separate Claude chat's log. Part 2 is in
  `agent/logs/`, with some messages removed and marked.
- **Other tracks:** tracks 1 and 2 are the kit's starters, unchanged.

## Credit

Built on the **Curio recruitment kit**, which supplied `curio_env/`, `docs/`, `example_agents/`, `layouts/`,
`round1/common/`, the starters, `observations.jsonl`, the images, `run_agent.py` and `smoke_test.py`. The kit's
own README is in the first commit: `git show b7e9d0d:README.md`.
