# Decisions

<!-- TODO Sanjay: check that each "Why" is your own reason, and change it where it is not. -->

The numbers come from `round1/track3_spatial/outputs/`, `CLAUDE.md` or the kit's code, as noted.

## Room graph or grid
- Chose: a graph. Rooms are nodes and doorways are edges. Both rooms share one doorway record.
- Why: the observations name the room and its exits, but never show walls or free floor. A graph stores exactly
  what was seen, and the questions are about rooms and doorways.
- Considered and rejected: an occupancy grid. Its cells would have to be guessed from noisy poses.

## BFS or A*
- Chose: breadth-first search (BFS).
- Why: every hop costs one action, so BFS already finds a route with the fewest hops. It agreed with
  Floyd-Warshall on all 200 random houses (`bfs_against_floyd_warshall` in `tests/scenarios.py`).
- Considered and rejected: A* and Dijkstra. Their routes would have the same length, with more code.

## House frame or robot frame
- Chose: object positions in the house frame, using the supplied `to_world_xy()`.
- Why: a bearing and distance from the robot change whenever it moves or turns. A house position stays the
  same, so sightings can be compared and averaged.
- Cost: an error in the pose becomes an error in every position (failure case 2).
- Considered and rejected: the robot frame, because every stored position would be out of date after each move.

## Greedy or optimal matching
- Chose: greedy. The closest allowed pair of detection and object is accepted first.
- Why: it is short and easy to explain, and gave the same result as optimal matching on all 51 supplied
  detections (`tests/compare_matching.py`).
- Cost: with two identical plants 0.6 m apart it gave 19.8% wrong IDs, against 0.0% for optimal matching.
- Considered and rejected: optimal (Hungarian) matching. The version in the comparison uses scipy, and
  `world_model.py` may only use the standard library.

## The matching limit: 1.0 m
- Chose: a detection can match an object up to 1.0 m away.
- Why: `CLAUDE.md` records shifts of up to 0.60 m for the same object in the supplied data. The limit leaves
  room above that.
- Cost: a real move under 1.0 m is averaged as noise (failure case 5).
- Considered and rejected: a limit close to 0.60 m, because slightly more noise would create false copies. Other
  limits were not measured.

## The confidence limit: 0.5
- Chose: ignore detections below 0.5, unless the object is partly hidden.
- Why: in the kit's code, false positives have a confidence of 0.20 to 0.45, and fully visible objects start at
  0.80. Partly hidden objects have 0.35 to 0.55, so they are recognised by `partially_visible` instead.
- Considered and rejected: one limit for everything. It would drop partly hidden objects or accept false
  positives.

## The duplicate limit: 0.3 m
- Chose: detections in one frame with the same label, no colour conflict and less than 0.3 m apart are one object.
- Why: **this is a guess, not a measured value.** The supplied data has no such duplicates to measure.
- Considered and rejected: using the 1.0 m matching limit here too. Pose noise shifts a whole frame together, so
  two detections that far apart in one frame are more likely to be two objects.

## When an object may change rooms
- Chose: only if it is already missing, has the same label and the same known colour, and it and one unmatched
  detection are each other's only candidates. If the new sighting comes first, the two are linked with
  `maybe_same_as` and joined once the old one is found missing.
- Why: a wrong merge mixes two histories and is never undone. A possible duplicate stays visible as a link.
- Cost: an object without a colour can never be confirmed as moved (failure case 3).
- Considered and rejected: moving an object as soon as the same label appears elsewhere. Two similar objects
  would become one.

## One missed sighting or two
- Chose: one missed sighting is enough to call an object missing, and so to allow a move or a late join.
- Why: the robot may visit a room only once more, and one miss lets the map react at once. In the supplied data
  the cup's move is found after a single miss, at step 15.
- Cost: one camera miss can merge two identical objects (failure case 1). 121 of 1000 long noisy runs had a
  mistake (`outputs/results.json`).
- Considered and rejected: waiting for two misses in a row. Real moves would be recognised later, or never if the
  robot does not come back. This was not built or measured.
