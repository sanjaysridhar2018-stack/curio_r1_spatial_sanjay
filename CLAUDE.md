# Curio Round 1, Track 3: spatial world model

## Goal
Build a map from a sequence of partial observations. It must know which rooms connect, which
doorways are unverified, and where each object was last seen. It must return the current map and
answer queries using only the robot's observations. Handle all the edge cases accurately.

Work in `round1/track3_spatial/`. Implement `starter/world_model.py`. Read
`docs/interface_contract.md` first.

## Hard rules
- Never read or import anything in `layouts/`.
- Dont edit `observations.jsonl`, `images/`, `curio_env/` or `starter/run_demos.py`.
- Keep every function name and signature in the starter. Extra optional arguments are fine.
- Standard library only in `world_model.py`. Pillow is allowed for drawing, pytest for tests.
- Keep the code short and readable with comments. I must be able to understand every line perfectly and spot if theres any logical errors.
- Do only the milestone I ask for, then stop and then show me the actual output i dont want any false claims that it works. Also dont change the expected answer in any way if u spot a mistake give me the reason why instead if changing on ur own.
- Never invent numbers. Every number in the write-up must come from a script in `tests/`.
- Commit after each milestone with a clear message. Never squash, amend or rewrite history.

## Design decisions (already made)
1. Room graph: rooms are nodes, doorways are edges. No grid.
2. Use BFS. Every hop costs the same (one action), so BFS already finds the route with the fewest hops.
   A* and Dijkstra would give a route of the same length with more code.
3. Object positions are stored in the house frame using the supplied `to_world_xy()`, because
   robot-frame positions change whenever the robot moves.
4. One doorway is one record shared by both rooms, so evidence from either side updates it.
5. Nothing is erased. New evidence changes the current belief and the old evidence stays in history.
6. Colour is the feature removed in the ablation, so it needs an on/off option
   (`WorldModel(use_colour=True)`).

## Input facts
- The supplied data uses `t` and exits like `"N"`. The simulator uses `step` and exits like
  `{"direction": "N", "doorway": true}`. Support both.
- Poses are noisy. The same object shifts by up to 0.60 m between supplied frames, so start with a
  matching gate of about 1.0 m. Average repeated sightings.
- `det_id` is valid for one frame only. Translate relation targets to my object IDs.
- Partly hidden objects have low confidence (0.35-0.55) and no colour or relations. False positives
  in noisy mode have confidence 0.20-0.45. Tell them apart with `partially_visible`.
- Noisy mode sometimes labels a cup as a mug.

## Behaviour
Doorways
- Seen but untried: `unknown`. Crossed: `open`. `door_locked`: `blocked`. It can change back.
- A failure for any other reason is recorded but does not block the doorway.
- If a step number is skipped, the previous room is unknown, so do not link rooms from that move.
- `RETURN` can jump several rooms. Never create an edge from it.
- When two half-known doorways turn out to be the same one, keep the evidence AND status of both.

Objects
- Each object stores: id, label, location (room), xy, state (colour, partially_visible), relations,
  last_seen_step, status, confidence and history. Relations use my object IDs, never det_id.
- Bad detections: if the label is missing, or the bearing or distance is missing or invalid, ignore
  the detection and record why. Do not mark an object with that label missing in that frame. If the
  label itself is missing, do not mark any object missing in that frame.
- Low confidence: ignore detections below 0.5, unless partially_visible is true. An ignored one still
  protects an object from being marked missing, but only if it has the same label, no colour conflict
  and is within 1.0 m of that object's stored position.
- Duplicates in one frame: same label, no colour conflict and less than 0.3 m apart count as one
  object. Point both det_ids to the same object ID.
- Use greedy matching, list all allowed detection-object pairs in the current room, sort by distance,
  and accept the closest first. The limit is 1.0 m. Use each object at most once per frame.
- Two different known colours never match. If a colour changes, create a new object.
- Unknown colour (such as a half-hidden object) may match in the same room within 1.0 m, but it never
  confirms a move or a merge.
- A cup and a mug may match, because noisy mode confuses them. Prefer an exact label.
- Missing: only if the robot is in that object's room and the frame has detections, except in the
  one-object empty frame case below. Set status to contradicted, halve the confidence once per missed
  step, and list the explanations (moved, hidden, missed).
- Empty frame: if two or more objects were expected, treat it as a camera failure. If only one was
  expected, mark it missing. A frame with no detections field proves nothing. To count the expected
  objects, count every object whose stored room is this one, including any already marked missing.
- Seen again in the same place: set status back to known and keep the missing sighting in history.
- Moves, to another room or within one: only if the object is already missing or was just missed in
  this frame, the label and known colour are the same, and it is the only candidate. Then restart
  the position average.
- Known limit: a move under 1.0 m is averaged as noise. This includes a red and a blue cup swapping
  places when they are less than 1.0 m apart: they keep their IDs, but their positions are averaged.
- Moves also need exactly one unmatched detection with that label and colour. If there are two or
  more, create new objects with maybe_same_as.
- Never merge on label alone. If the evidence is unclear, create a new object with maybe_same_as.
- Clearing doubt: if an object is seen again in its own room after the other object was first seen,
  they are two different objects, so remove the maybe_same_as link.
- Late join: if an object goes missing and exactly one newer object has maybe_same_as pointing to it,
  with the same label and same known colour, and that newer object is not missing, join them. Keep the
  older ID, both histories, and the newer room and position. Update relations that used the removed ID.
- Label: an object's label is the most common label in its history; on a tie, keep the first. Its ID
  never changes.
- When use_colour=False, ignore colour in every matching decision.

Bad input
- Check the observation before changing any state. If the step or location_id is missing or invalid,
  ignore the whole frame and record why.
- Old or duplicate observation (step <= last step): ignore the whole frame and record it.
- If the pose is invalid, keep the room and doorway information, but do not update positions or
  match objects. Do not mark any object missing in that frame.
- Accept only exits N, E, S and W. Record and ignore anything else.

Rooms
- Unvisited rooms behind doorways are `inferred` and kept apart from visited rooms.

Evidence labels: `known`, `unknown`, `inferred`, `contradicted`, each with its source step.
