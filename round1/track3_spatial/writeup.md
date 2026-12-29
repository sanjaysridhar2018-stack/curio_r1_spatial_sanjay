# Track 3 write-up: a map that can change its mind

The robot sees one room at a time, with noisy poses, and things change while it is away. The model turns these
frames into a map that says what is known, how it is known, and what no longer fits.

## Map representation

The map is a graph. **Rooms** are nodes and **doorways** are edges. Both rooms share one doorway record, so evidence
from either side updates the same belief. A doorway is `unknown` until it is tried, `open` once crossed, and
`blocked` when it was found locked. It can change back. Routes use breadth-first search over open doorways only.

**Objects** are stored in the house frame, because positions relative to the robot change whenever it moves. Each
has an ID, room, average position, colour, relations and history. New evidence changes the current belief, but the
old evidence stays, with the step it came from.

| After observations 0-9 | After all 23 |
|---|---|
| <img src="outputs/map_first_10.png" alt="Map after step 9: five rooms, three untried doorways" width="400"> | <img src="outputs/map_final.png" alt="Map after step 22: six rooms, one locked doorway, the red cup moved to R3" width="400"> |

After step 9, three doorways are untried. By the end, two things have changed: the doorway between R4 and R5 was
found locked at step 17, and the red cup, missing from R4 at step 15, was found in R3 at step 19.

## Object matching

1. **Filter.** Detections with missing or invalid values, or a confidence below 0.5, are ignored and recorded. Partly
   hidden objects are kept despite their low confidence.
2. **Place.** Bearing and distance become a position in the house.
3. **Match.** Every allowed pair of a detection and a known object in the room is listed. The label must fit, two
   known colours must not differ, and the distance is at most 1.0 m. The closest pair is accepted first. A cup and a
   mug may match, because noisy vision confuses them.
4. **Find missing objects.** An object that should be there but is not becomes `contradicted`, and its confidence is
   halved.
5. **Move or create.** A missing object moves only if it and one new detection, with the same label and known
   colour, are each other's only candidates. Otherwise a new object is created, with `maybe_same_as` if it could be
   an old one. The two are joined later if the old one turns out to be missing.

## Results

The right answers were written by hand from `observations.jsonl`, or follow from the story of each scenario. All
numbers come from `tests/evaluate.py`. "Without colour" is the ablation.

| Rate | With colour | Without colour |
|---|---|---|
| Supplied data: matching errors | 0 / 51 (0.00%) | 0 / 51 (0.00%) |
| Supplied data: query accuracy | 25 / 25 (100.00%) | 25 / 25 (100.00%) |
| Scenarios: matching errors | 1 / 7256 (0.01%), **but 12.1% of long noisy runs had a mistake** | 24 / 7256 (0.33%), but 20.9% of long noisy runs |
| Scenarios: query accuracy | 311 / 312 (99.68%) | 288 / 303 (95.05%) |
| Scenarios: success rate | 11 / 12 (91.67%) | 10 / 12 (83.33%) |
| Long noisy runs with any mistake | 121 / 1000 (12.10%) | 209 / 1000 (20.90%) |

The matching error rate alone looks better than the model is. One wrong join spoils the identity of an object, but
adds only a few wrong detections among thousands. The 1000 long runs show how often that happens: 200 frames each,
with missed detections, false positives, and cups labelled as mugs.

One scenario fails: `long_noisy_run`, for the reason in failure 1 below. It counts as failed in every number.

## Ablation: without colour

On the supplied data nothing changes, because no label there has two different objects. The scenarios show what
colour is worth. When a red and a blue cup swap places 2 m apart, the model without colour does not notice. In the
long runs, colour limits shared IDs to the two identical red cups. Without it, the blue cup and the white mug are
mixed up as well.

There are 9 fewer checks without colour, because in the long runs an object's label and room are checked only if
it has exactly one ID. So 95.05% is a little too good.

## Three failures

None of these is fixed. All six cases, with their inputs, are in [failure_cases.md](outputs/failure_cases.md).

**1. One missed detection joins two identical cups.** Two identical red cups stand in rooms A and D. The camera
misses the cup in A once. That looks exactly like a cup that has left, so the model joins it with the cup in D: it
knows 1 cup instead of 2. When A's cup is seen again it gets a new ID, but the join is never undone, and `cup_1`
keeps a history from both rooms.

**2. The pose jumps 2 m for one frame.** Everything seems to shift with the pose. The red cup is recorded as moving
2 m and back, and a lamp without colour gets a false copy. The model never checks whether a pose is plausible.

**3. An object without colour moves to another room.** A remote is carried from A to B. The model keeps `remote_1` as
missing in A and creates `remote_2` in B, linked by `maybe_same_as`. A move needs a known colour, because a label
alone could belong to another object. This is the price of avoiding wrong merges.

## Where the map could be wrong

The final map says the red cup in R3 is the one that was in R4. The robot never saw it move. It saw a red cup in R4 at
steps 6 and 7, no cup there at step 15, and a red cup in R3 at step 19. Two different red cups, one taken away and one
put down, would look exactly the same. The hand-written right answers assume one cup too, so the 0 / 51 cannot
reveal this mistake.

## What to try next

None of these has been built or measured.

- **Wait for two misses in a row** before joining. This should help with failure 1, but real moves would be
  recognised later. The 1000 long runs could measure both effects.
- **Compare the pose with the room's stored position**, and do not place objects when they are too far apart. This
  targets failure 2.
- **Undo a join** when both objects are seen again, using the history that is already kept.
- **Optimal instead of greedy matching.** In `tests/compare_matching.py`, for two identical plants 0.6 m apart, greedy
  gave 19.8% wrong IDs and optimal 0.0%.
