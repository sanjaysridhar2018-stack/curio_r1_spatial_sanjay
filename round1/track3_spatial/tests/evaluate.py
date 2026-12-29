"""Measures the world model with colour (before) and without colour (after, the ablation).

    cd round1/track3_spatial && python tests/evaluate.py

Writes outputs/results.json and outputs/results.md. Every seed is fixed, so the numbers are always the same.
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

TRACK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TRACK / "starter"))
import scenarios  # noqa: E402
from world_model import WorldModel, to_world_xy  # noqa: E402

OBS = [json.loads(line) for line in (TRACK / "observations.jsonl").read_text().splitlines()]
LONG_RUNS = 1000

# ================================================================ supplied data: right answers, by hand
# The true object behind d0, d1, d2 ... of every step, read from observations.jsonl.
# One assumption: the red cup in R4 (steps 6, 7) and the red cup in R3 (step 19) are the same cup.
TRUE_OBJECTS = {
    0: ["mat"], 1: ["mat"],
    2: ["plant"], 3: ["plant"],
    4: ["coffee table", "remote", "sofa"], 5: ["coffee table", "remote", "sofa"],
    6: ["chair", "red cup", "saucer", "dining table"], 7: ["chair", "red cup", "saucer", "dining table"],
    8: ["bed", "lamp"], 9: ["bed", "lamp"],
    10: ["plant"],
    11: ["counter", "fridge", "kettle"], 12: ["counter", "fridge", "kettle"],
    13: ["plant"],
    14: ["bed", "lamp"],
    15: ["chair", "saucer", "dining table"],
    16: ["bed", "lamp"], 17: ["bed", "lamp"],
    18: ["plant"],
    19: ["counter", "red cup", "fridge", "kettle"],
    20: ["plant"],
    21: ["coffee table", "remote", "sofa"],
    22: ["chair", "saucer", "dining table"]}


def route(m, a, b):
    found = m.shortest_known_route(a, b)
    return found and found["rooms"]


def where(m, label, **attributes):
    found = m.last_seen(label, **attributes)
    return found and (found["location"], found["last_seen_step"])


def untried(m):
    return sorted((d["from"], d["direction"]) for d in m.unverified_connections())


def relations(m, a, b):
    return sorted({(r["type"], r["source"], r["status"])
                   for pair in m.relation_between(a, b)["pairs"] for r in pair["relations"]})


def labels(m, room, key="objects"):
    return sorted(o["label"] for o in m.get_spatial_context(room)[key])


# (after this step, question, right answer worked out by hand, how to ask the model)
SUPPLIED_CHECKS = [
    (9, "rooms reachable from R0", ["R1", "R2", "R4", "R5"], lambda m: m.reachable_rooms("R0")),
    (9, "untried doorways", [("R1", "N"), ("R1", "W"), ("R5", "S")], untried),
    (9, "route R0 to R4", ["R0", "R1", "R2", "R4"], lambda m: route(m, "R0", "R4")),
    (9, "is R1 joined to R5 (not crossed yet)", None, lambda m: m.connection_between("R1", "R5")["connected"]),
    (9, "is R0 joined to R4", False, lambda m: m.connection_between("R0", "R4")["connected"]),
    (9, "cup and saucer", [("next_to", 7, "known")], lambda m: relations(m, "cup", "saucer")),
    (9, "where is the red cup", ("R4", 7), lambda m: where(m, "cup", color="red")),
    (10, "untried doorways after crossing R5-R1", [("R1", "W")], untried),
    (12, "objects in R3", ["counter", "fridge", "kettle"], lambda m: labels(m, "R3")),
    (15, "what is missing from R4", ["cup"], lambda m: labels(m, "R4", "missing_objects")),
    (16, "route R5 to R4 while the door is open", ["R5", "R4"], lambda m: route(m, "R5", "R4")),
    (17, "can the robot pass from R5 to R4", False, lambda m: m.connection_between("R5", "R4")["passable"]),
    (17, "route R5 to R4 after the lock", ["R5", "R1", "R2", "R4"], lambda m: route(m, "R5", "R4")),
    (22, "number of rooms and doorways", (6, 6), lambda m: (len(m.get_map()["rooms"]), len(m.get_map()["doors"]))),
    (22, "untried doorways at the end", [], untried),
    (22, "where is the red cup", ("R3", 19), lambda m: where(m, "cup", color="red")),
    (22, "number of cups", 1, lambda m: sum(o["label"] == "cup" for o in m.get_map()["objects"].values())),
    (22, "cup and counter", [("on", 19, "known")], lambda m: relations(m, "cup", "counter")),
    (22, "cup and saucer", [("next_to", 7, "contradicted")], lambda m: relations(m, "cup", "saucer")),
    (22, "remote and coffee table", [("on", 21, "known")], lambda m: relations(m, "remote", "coffee_table")),
    (22, "where is the plant", ("R1", 20), lambda m: where(m, "plant")),
    (22, "where is the lamp", ("R5", 17), lambda m: where(m, "lamp")),
    (22, "objects in R4", ["chair", "dining_table", "saucer"], lambda m: labels(m, "R4")),
    (22, "what is worth rechecking", ([["R4", "R5"]], []),
     lambda m: ([sorted(d["sides"]) for d in m.promising_unexplored()["recheck"]["locked_doorways"]],
                m.promising_unexplored()["recheck"]["missing_objects"])),
    (22, "what changed, and when", [(15, "object missing"), (17, "doorway locked"), (19, "object moved")],
     lambda m: [(c["step"], c["what"]) for c in m.get_map()["changes"]]),
]


# ================================================================ scoring
def wrong_assignments(pairs):
    """pairs: one (real object, object id) per detection. Each real object owns one id, and each id has one
    owner: the pair that occurs most often is settled first. Every detection with another id is wrong."""
    own = {}
    for (real, object_id), _ in sorted(Counter(pairs).items(), key=lambda item: (-item[1], item[0])):
        if real not in own and object_id not in own.values():
            own[real] = object_id
    return sum(own.get(real) != object_id for real, object_id in pairs)


def measure_supplied(use_colour):
    model, pairs, right, failed = WorldModel(use_colour=use_colour), [], 0, []
    for observation in OBS:
        step = observation["t"]
        model.update_world_model(observation)
        # The model stores each sighting at its measured position. That tells us which detection it came from.
        for obj in model.objects.values():
            for event in obj["history"]:
                if event["step"] == step and event["event"] == "seen":
                    for d, real in zip(observation["detections"], TRUE_OBJECTS[step], strict=True):
                        xy = to_world_xy(observation["pose"], d["bearing_deg"], d["distance_m"])
                        if d["label"] == event["label"] and math.dist(xy, event["xy"]) < 1e-9:
                            pairs.append((real, obj["id"]))
        for after, question, answer, ask in SUPPLIED_CHECKS:
            if after == step:
                if ask(model) == answer:
                    right += 1
                else:
                    failed.append(f"after step {after}: {question}")
    pairs = [(real, model.joined_ids.get(object_id, object_id)) for real, object_id in pairs]
    total = sum(len(names) for names in TRUE_OBJECTS.values())
    return {"wrong": wrong_assignments(pairs), "detections": len(pairs), "refused": total - len(pairs),
            "right": right, "checks": len(SUPPLIED_CHECKS), "failed_checks": failed}


class RecordedHouse(scenarios.House):
    """A House that is remembered, because one scenario can build many. The story stays the same."""
    built = []

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self.real_detections = 0
        RecordedHouse.built.append(self)

    def send(self, frame, change=None):
        sent = super().send(frame, change)
        if sent:
            self.real_detections += sum(d["real"] != scenarios.FALSE_POSITIVE for d in sent["detections"])
        return sent


def run_scenario(run, use_colour, **options):
    """-> (the finished house with its checks, every house that was built)"""
    original, RecordedHouse.built, RecordedHouse.use_colour = scenarios.House, [], use_colour
    scenarios.House = RecordedHouse
    try:
        return run(**options), RecordedHouse.built
    finally:
        scenarios.House = original


def measure_scenarios(use_colour):
    rows = []
    for s in scenarios.SCENARIOS:
        finished, houses = run_scenario(s["run"], use_colour)
        row = {"name": s["name"], "wrong": 0, "detections": 0, "refused": 0,
               "right": len(finished.results) - len(finished.failures()), "checks": len(finished.results),
               "failed_checks": [what for what, _, _ in finished.failures()]}
        for house in houses:
            pairs = [(real, house.model.joined_ids.get(object_id, object_id))
                     for _, real, object_id in house.sightings if real != scenarios.FALSE_POSITIVE]
            row["wrong"] += wrong_assignments(pairs)
            row["detections"] += len(pairs)
            row["refused"] += house.real_detections - len(pairs)
        rows.append(row)
    return rows


def measure_long_runs(use_colour):
    """-> (seeds of long_noisy_run with at least one wrong check, how many runs mixed up which objects)"""
    finished, houses = run_scenario(scenarios.long_noisy_run, use_colour, seeds=range(LONG_RUNS))
    seeds = sorted({int(what.split(":")[0].split()[1]) for what, _, _ in finished.failures()})
    mixed = Counter()
    for house in houses:
        ids = house.ids()
        groups = [sorted(real for real, found in ids.items() if i in found) for i in set().union(*ids.values())]
        mixed.update({" + ".join(group) for group in groups if len(group) > 1})
    return seeds, dict(sorted(mixed.items(), key=lambda item: (-item[1], item[0])))


def measure(use_colour):
    supplied, rows = measure_supplied(use_colour), measure_scenarios(use_colour)
    seeds, mixed = measure_long_runs(use_colour)
    total = {key: sum(row[key] for row in rows) for key in ("wrong", "detections", "refused", "right", "checks")}
    return {"rates": {  # name: [count, out of]
                "supplied: matching errors": [supplied["wrong"], supplied["detections"]],
                "supplied: query accuracy": [supplied["right"], supplied["checks"]],
                "scenarios: matching errors": [total["wrong"], total["detections"]],
                "scenarios: query accuracy": [total["right"], total["checks"]],
                "scenarios: success rate": [sum(not row["failed_checks"] for row in rows), len(rows)],
                "long_noisy_run: runs with any mistake": [len(seeds), LONG_RUNS]},
            "supplied": supplied, "scenarios": rows, "scenario_detections_refused": total["refused"],
            "long_runs": {"failed_seeds": seeds, "runs_that_mixed_up": mixed}}


# ================================================================ the report
# Written by hand after looking at the runs, together with the counts each sentence was written for.
# If a count changes later, the report says so instead of repeating a sentence that may be wrong.
EXPLAINED = {
    "supplied: matching errors": ([0, 51], [0, 51],
        "No change: no label has two different objects here, so label, room and distance are enough."),
    "supplied: query accuracy": ([25, 25], [25, 25],
        "No change, for the same reason: every object is matched the same way with and without colour."),
    "scenarios: matching errors": ([1, 7256], [24, 7256],
        "Worse: without colour, cups and mugs of any colour can be taken for each other when one goes missing "
        "(22 errors in the long runs) or when two swap places (2 errors)."),
    "scenarios: query accuracy": ([311, 312], [288, 303],
        "Worse: the swap gets 4 checks wrong and the long runs 11 instead of 1, and 9 checks could not be asked "
        "because the object no longer had exactly one ID."),
    "scenarios: success rate": ([11, 12], [10, 12],
        "Worse: the red and blue cup swap now fails too, because the model does not notice that they swapped."),
    "long_noisy_run: runs with any mistake": ([121, 1000], [209, 1000],
        "Worse: with colour only the two identical red cups share an ID, but without it the blue cup and the white "
        "mug get mixed up as well."),
}
HOW_COUNTED = {
    "matching errors": "wrong assignments / detections of real objects that got an ID. Each real object owns the ID "
                       "it got most often, and an ID has one owner. IDs joined later count as the ID they were "
                       "joined into. False positives are not counted here.",
    "query accuracy": "right answers / checks. The right answers come from observations.jsonl or from the "
                      "scenario's story, never from the model. In the long runs, an object's label and room are "
                      "checked only if it has exactly one ID, so with many ID mistakes this rate looks a little "
                      "too good.",
    "success rate": "scenarios with every check right / 12. The known failure, long_noisy_run, counts as failed.",
    "runs with any mistake": f"runs of long_noisy_run with at least one wrong check / {LONG_RUNS} seeds "
                             f"(0 to {LONG_RUNS - 1}), 200 frames each.",
}


def show(count):
    return f"{count[0]} / {count[1]} ({100 * count[0] / count[1]:.2f}%)"


def report(before, after):
    lines = ["# Results", "",
             "Before: with colour. After: `use_colour=False`, nothing else changed.",
             "Made by `python tests/evaluate.py`. All seeds are fixed.", "",
             "| Rate | Before | After | Why it differs |", "|---|---|---|---|"]
    for name in before["rates"]:
        b, a = before["rates"][name], after["rates"][name]
        written_for_b, written_for_a, sentence = EXPLAINED[name]
        if (b, a) != (written_for_b, written_for_a):
            sentence = "TO DO: the counts changed since this was explained."
        lines.append(f"| {name} | {show(b)} | {show(a)} | {sentence} |")
    lines += ["", "## How each rate was counted", ""]
    lines += [f"- **{name}**: {text}" for name, text in HOW_COUNTED.items()]
    lines += [f"- **Detections without an ID**: {before['scenario_detections_refused']} in the scenarios, all in the "
              "bad frames run, where frames were damaged, repeated or late on purpose. They are in no rate.",
              "- **One assumption** in the supplied data: the red cup in R4 and the red cup in R3 are the same cup.",
              "", "## Each scenario", "",
              "| Scenario | Matching errors before | after | Checks right before | after |", "|---|---|---|---|---|"]
    for b, a in zip(before["scenarios"], after["scenarios"], strict=True):
        errors = [f"{r['wrong']} / {r['detections']}" if r["detections"] else "no objects" for r in (b, a)]
        checks = [f"{r['right']} / {r['checks']}" + (" **failed**" if r["failed_checks"] else "") for r in (b, a)]
        lines.append(f"| {b['name']} | {errors[0]} | {errors[1]} | {checks[0]} | {checks[1]} |")
    lines += ["", f"## Which objects were mixed up in the {LONG_RUNS} long runs", "",
              "One run can appear in several rows.", "", "| Objects sharing one ID | Runs before | Runs after |",
              "|---|---|---|"]
    b, a = (r["long_runs"]["runs_that_mixed_up"] for r in (before, after))
    lines += [f"| {group} | {b.get(group, 0)} | {a.get(group, 0)} |"
              for group in sorted(set(a) | set(b), key=lambda g: (-b.get(g, 0), -a.get(g, 0), g))]
    return "\n".join(lines) + "\n"


def main():
    before, after = measure(True), measure(False)
    text = report(before, after)
    out = TRACK / "outputs"
    (out / "results.json").write_text(json.dumps({"with_colour": before, "without_colour": after}, indent=2) + "\n")
    (out / "results.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
