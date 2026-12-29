# Development log

Written from the commit history. Dates are commit dates.

## 2026-12-28
<!-- TODO Sanjay: confirm this entry, and add anything the commits do not show. -->
- Did:
  - Imported the kit (`b7e9d0d`).
  - Built the room and doorway map with BFS routes and the first tests (`20db257`).
  - Added room positions and the `passable` answer, and committed the demo outputs (`220383d`).
- Broke / got stuck on: an old frame that arrived late moved the robot back to an earlier room. Fixed in
  `220383d`.
- Next: objects.

## 2026-12-29
<!-- TODO Sanjay: confirm this entry, and add anything the commits do not show. -->
- Did:
  - Added `CLAUDE.md` to the repository and corrected conflicting rules (`a980cb5`, `2b56f20`).
  - Handled bad input (`fe26938`).
  - Built object matching (`e925709`), then missing sightings, moves and late joins (`dc63c18`), after adding
    their rules to `CLAUDE.md` (`daaa4e1`).
  - Added `AI_USE.md` and `.gitignore`, and stopped tracking `.pyc` files (`bccd8d3`).
  - Drew both map pictures (`07d6454`).
  - Wrote 12 whole-run scenarios (`256705b`), the measurements and colour ablation (`5ad8ccf`), and the failure
    cases (`d534f9e`).
- Broke / got stuck on:
  - A locked doorway hid an open one between the same two rooms. Fixed in `fe26938`.
  - Five older tests failed after the move rules were added, because they expected the old behaviour. They were
    updated in `e9f52cd`.
  - The cup's old relation to the saucer disappeared after it moved. Fixed in `e9f52cd`.
  - `long_noisy_run` fails: one missed detection can merge two identical cups. Kept as a known failure.
- Next: the documents, the screen recording and the agent logs.
