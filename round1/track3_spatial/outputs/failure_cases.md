# Failure cases

Made by `python tests/failure_cases.py`. What the system did is read from the model after a real run. These cases do not change the rates in `results.md`.

## 1. One missed detection joins two identical cups

**Input:** Two identical red cups stand in rooms A and D and never move. The robot sees A, then D, then A again, where the camera misses the cup once. It then looks at A once more and sees the cup.

| | What the system did | What it should have done |
|---|---|---|
| cups known right after the missed detection | `1` | `2` |
| rooms in cup_1's history at the end | `['A', 'D']` | `['A']` |
| ID mistakes at the end | `['cup in A became cup_1, cup_3', 'cup_1 mixes cup in A, cup in D']` | `[]` |

**Why:** A missed cup looks exactly like a cup that has left. The late join rule then takes the cup in D for the one from A. Nothing undoes a join later.

**Fixed?** Not fixed. The late join rule was kept on purpose. In `results.json`, 121 / 1000 long noisy runs had a mistake.

## 2. The pose jumps 2 m for one frame

**Input:** A red cup and a lamp without colour stand still in one room. In the second of three frames the reported pose is 2 m too far east.

| | What the system did | What it should have done |
|---|---|---|
| recorded moves | `[(1, 'cup_1', [1.0, 1.0], [3.0, 1.0]), (2, 'cup_1', [3.0, 1.0], [1.0, 1.0])]` | `[]` |
| lamps | `['lamp_1', 'lamp_2']` | `['lamp_1']` |

**Why:** Positions are computed from the reported pose, so everything seems to shift by 2 m, more than the 1.0 m limit. The cup's colour confirms a move. The lamp has no colour, so it becomes a new object. The model never checks whether a pose is plausible.

**Fixed?** Not fixed. Comparing the pose with the room's stored position could catch it, but that is not built.

## 3. An object without colour moves to another room

**Input:** The remote has no colour. The robot sees it in A. It is then carried to B. The robot finds it gone from A and then sees it in B.

| | What the system did | What it should have done |
|---|---|---|
| remotes, with their room and status | `[('remote_1', 'A', 'contradicted'), ('remote_2', 'B', 'known')]` | `[('remote_1', 'B', 'known')]` |
| maybe_same_as of the last remote | `['remote_1']` | `[]` |

**Why:** A move needs the same known colour, because a label alone could belong to another object. The remote has no colour, so its move can never be confirmed.

**Fixed?** Not fixed, by design: the rule prefers a possible duplicate, linked with `maybe_same_as`, to a wrong merge.

## 4. Greedy matching swaps two identical plants

**Input:** Two identical plants stand 0.6 m apart. In the second frame the reported pose is 0.35 m too far east, which is within the noise of the supplied data.

| | What the system did | What it should have done |
|---|---|---|
| ID of the left plant in frame 2 | `plant_2` | `plant_1` |
| ID of the right plant in frame 2 | `plant_1` | `plant_2` |

**Why:** The left plant now seems closer to the right plant's old place. Greedy matching takes that closest pair first and leaves the wrong ID for the other plant. Optimal matching compares the pairs together.

**Fixed?** Not fixed. Greedy matching was kept on purpose. `compare_matching.py` measured 19.8% wrong IDs for greedy and 0.0% for optimal matching, for 2 identical plants 0.6 m apart without missed detections.

## 5. A red and a blue cup swap places close together

**Input:** A red and a blue cup stand 0.8 m apart and are seen once. They then swap places and are seen again.

| | What the system did | What it should have done |
|---|---|---|
| position of the red cup | `[0.0, 1.0]` | `[0.4, 1.0]` |
| position of the blue cup | `[0.0, 1.0]` | `[-0.4, 1.0]` |

**Why:** Each colour finds its own old position within the 1.0 m limit, so the move is taken for pose noise and averaged. Both averages end up halfway between the two places.

**Fixed?** Not fixed. It is listed as a known limit in `CLAUDE.md`. The IDs stay right, only the positions are wrong.

## 6. One frame has a far too large step number

**Input:** The robot stands in A. One frame arrives with step 999999 instead of 1. The robot then walks to B and looks around there, in 3 more good frames.

| | What the system did | What it should have done |
|---|---|---|
| room the robot is in | `A` | `B` |
| good frames ignored afterwards | `3` | `0` |
| objects known | `['bed_1']` | `['bed_1', 'lamp_1']` |

**Why:** The model accepts any larger step number, because steps may be skipped. After that, every real step is smaller than the last one, so the rule for old frames refuses it.

**Fixed?** Not fixed. A limit on how far a step may jump could catch it, but that is not built.

Dropped because they did not fail: none.

# Bugs that were found and fixed

Each one was run with the code just before the fix and with the fix.

| Bug | Input | Before the fix | With the fix | Fixed in |
|---|---|---|---|---|
| An old frame moved the robot back | The supplied steps 0 to 17, then step 4 again. Which room is the robot in? | `R2` | `R5` | `220383d` |
| A locked doorway hid an open one | Two doorways join A and B, one locked and one open. Is the way passable? | `False` | `True` | `fe26938` |
| The cup's old relation disappeared | All supplied steps. What is the relation between the cup and the saucer? | `[]` | `[('cup_1', 'next_to', 'saucer_1', 7, 'contradicted'), ('saucer_1', 'next_to', 'cup_1', 7, 'contradicted')]` | `e9f52cd` |
