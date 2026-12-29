# Results

Before: with colour. After: `use_colour=False`, nothing else changed.
Made by `python tests/evaluate.py`. All seeds are fixed.

| Rate | Before | After | Why it differs |
|---|---|---|---|
| supplied: matching errors | 0 / 51 (0.00%) | 0 / 51 (0.00%) | No change: no label has two different objects here, so label, room and distance are enough. |
| supplied: query accuracy | 25 / 25 (100.00%) | 25 / 25 (100.00%) | No change, for the same reason: every object is matched the same way with and without colour. |
| scenarios: matching errors | 1 / 7256 (0.01%) | 24 / 7256 (0.33%) | Worse: without colour, cups and mugs of any colour can be taken for each other when one goes missing (22 errors in the long runs) or when two swap places (2 errors). |
| scenarios: query accuracy | 311 / 312 (99.68%) | 288 / 303 (95.05%) | Worse: the swap gets 4 checks wrong and the long runs 11 instead of 1, and 9 checks could not be asked because the object no longer had exactly one ID. |
| scenarios: success rate | 11 / 12 (91.67%) | 10 / 12 (83.33%) | Worse: the red and blue cup swap now fails too, because the model does not notice that they swapped. |
| long_noisy_run: runs with any mistake | 121 / 1000 (12.10%) | 209 / 1000 (20.90%) | Worse: with colour only the two identical red cups share an ID, but without it the blue cup and the white mug get mixed up as well. |

## How each rate was counted

- **matching errors**: wrong assignments / detections of real objects that got an ID. Each real object owns the ID it got most often, and an ID has one owner. IDs joined later count as the ID they were joined into. False positives are not counted here.
- **query accuracy**: right answers / checks. The right answers come from observations.jsonl or from the scenario's story, never from the model. In the long runs, an object's label and room are checked only if it has exactly one ID, so with many ID mistakes this rate looks a little too good.
- **success rate**: scenarios with every check right / 12. The known failure, long_noisy_run, counts as failed.
- **runs with any mistake**: runs of long_noisy_run with at least one wrong check / 1000 seeds (0 to 999), 200 frames each.
- **Detections without an ID**: 8 in the scenarios, all in the bad frames run, where frames were damaged, repeated or late on purpose. They are in no rate.
- **One assumption** in the supplied data: the red cup in R4 and the red cup in R3 are the same cup.

## Each scenario

| Scenario | Matching errors before | after | Checks right before | after |
|---|---|---|---|---|
| doorway_open_locked_open_locked | no objects | no objects | 5 / 5 | 5 / 5 |
| ring_detour_then_no_route | no objects | no objects | 4 / 4 | 4 / 4 |
| locked_from_one_side_crossed_from_the_other | no objects | no objects | 5 / 5 | 5 / 5 |
| dropped_frame_then_return | no objects | no objects | 7 / 7 | 7 / 7 |
| red_cup_moves_twice_beside_an_identical_cup | 0 / 22 | 0 / 22 | 4 / 4 | 4 / 4 |
| cup_found_before_old_room_is_rechecked | 0 / 8 | 0 / 8 | 5 / 5 | 5 / 5 |
| two_identical_plants_with_noise | 0 / 20 | 0 / 20 | 4 / 4 | 4 / 4 |
| red_and_blue_cup_swap | 0 / 6 | 2 / 6 | 5 / 5 | 1 / 5 **failed** |
| hidden_cup_inspected_then_moved | 0 / 7 | 0 / 7 | 5 / 5 | 5 / 5 |
| long_noisy_run | 1 / 7187 | 22 / 7187 | 258 / 259 **failed** | 239 / 250 **failed** |
| bad_frames_in_a_normal_run | 0 / 6 | 0 / 6 | 6 / 6 | 6 / 6 |
| bfs_against_floyd_warshall | no objects | no objects | 3 / 3 | 3 / 3 |

## Which objects were mixed up in the 1000 long runs

One run can appear in several rows.

| Objects sharing one ID | Runs before | Runs after |
|---|---|---|
| other red cup + red cup | 120 | 65 |
| blue cup + other red cup | 0 | 75 |
| blue cup + red cup | 0 | 60 |
| blue cup + white mug | 0 | 13 |
| other red cup + white mug | 0 | 9 |
| red cup + white mug | 0 | 9 |
| blue cup + other red cup + red cup | 0 | 8 |
| blue cup + other red cup + white mug | 0 | 1 |
