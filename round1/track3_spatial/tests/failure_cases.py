"""Runs the known failure cases and three bugs that were fixed, and writes outputs/failure_cases.md.

    cd round1/track3_spatial && python tests/failure_cases.py

Everything under "what the system did" is read from the model after a real run. Case 4 also runs
compare_matching.py, which needs numpy and scipy. The fixed bugs are run with the old code from git.
"""
import json
import re
import subprocess
import sys
import types
from pathlib import Path

TRACK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TRACK / "starter"))
from scenarios import House, hub  # noqa: E402

OBS = [json.loads(line) for line in (TRACK / "observations.jsonl").read_text().splitlines()]
CASES = []


def case(title, given, why, fixed):
    """Registers a failure case. The function runs it and returns [(what, should have done, what it did)]."""
    def register(run):
        CASES.append({"title": title, "given": given, "why": why, "fixed": fixed, "run": run})
        return run
    return register


def one_room(**objects):
    """A house with one room, A. objects: name -> (label, position in the room, colour)"""
    house = House({"A": (0, 0)}, [], "A")
    for real, (label, at, colour) in objects.items():
        house.put(real, label, "A", at, colour)
    return house


def ids(model, label):
    return [i for i, o in model.objects.items() if o["label"] == label]


def position(obj):
    return [round(v, 2) + 0.0 for v in obj["xy"]]  # + 0.0 turns -0.0 into 0.0


def rooms_seen(obj):
    return list(dict.fromkeys(e["location"] for e in obj["history"] if e["event"] == "seen"))


# ================================================================ the cases
@case("One missed detection joins two identical cups",
      "Two identical red cups stand in rooms A and D and never move. The robot sees A, then D, then A again, "
      "where the camera misses the cup once. It then looks at A once more and sees the cup.",
      "A missed cup looks exactly like a cup that has left. The late join rule then takes the cup in D for the "
      "one from A. Nothing undoes a join later.",
      "Not fixed. The late join rule was kept on purpose. In `results.json`, {long_runs} long noisy runs had a "
      "mistake.")
def identical_cups_joined():
    house = hub()
    house.put("cup in A", "cup", "A", (1, 1), "red")
    house.put("cup in D", "cup", "D", (1, 1), "red")
    model = house.model
    house.send(house.frame())
    house.walk("NSWE")  # A, hall, D, hall
    house.walk("N", lambda f: {**f, "detections": [d for d in f["detections"] if d["real"] != "cup in A"]})
    after_miss = len(ids(model, "cup"))
    house.look()
    return [("cups known right after the missed detection", 2, after_miss),
            ("rooms in cup_1's history at the end", ["A"], rooms_seen(model.objects["cup_1"])),
            ("ID mistakes at the end", [], house.id_mistakes())]


@case("The pose jumps 2 m for one frame",
      "A red cup and a lamp without colour stand still in one room. In the second of three frames the reported "
      "pose is 2 m too far east.",
      "Positions are computed from the reported pose, so everything seems to shift by 2 m, more than the 1.0 m "
      "limit. The cup's colour confirms a move. The lamp has no colour, so it becomes a new object. The model "
      "never checks whether a pose is plausible.",
      "Not fixed. Comparing the pose with the room's stored position could catch it, but that is not built.")
def pose_jump():
    house = one_room(cup=("cup", (1, 1), "red"), lamp=("lamp", (-1, 1), None))
    house.send(house.frame())
    house.look(lambda f: {**f, "pose": {**f["pose"], "x": f["pose"]["x"] + 2}})
    house.look()
    model = house.model
    return [("recorded moves", [], [(c["step"], c["id"], position(c["old"]), position(c["new"]))
                                    for c in model.changes if c["what"] == "object moved"]),
            ("lamps", ["lamp_1"], ids(model, "lamp"))]


@case("An object without colour moves to another room",
      "The remote has no colour. The robot sees it in A. It is then carried to B. The robot finds it gone from A "
      "and then sees it in B.",
      "A move needs the same known colour, because a label alone could belong to another object. The remote has "
      "no colour, so its move can never be confirmed.",
      "Not fixed, by design: the rule prefers a possible duplicate, linked with `maybe_same_as`, to a wrong merge.")
def colourless_object_moves():
    house = hub()
    house.put("remote", "remote", "A", (1, 1))
    house.send(house.frame())
    house.walk("NS")
    house.objects["remote"]["room"] = "B"
    house.walk("NSE")  # A: gone, hall, B: there
    model = house.model
    return [("remotes, with their room and status", [("remote_1", "B", "known")],
             [(i, model.objects[i]["location"], model.objects[i]["status"]) for i in ids(model, "remote")]),
            ("maybe_same_as of the last remote", [], model.objects[ids(model, "remote")[-1]]["maybe_same_as"])]


@case("Greedy matching swaps two identical plants",
      "Two identical plants stand 0.6 m apart. In the second frame the reported pose is 0.35 m too far east, "
      "which is within the noise of the supplied data.",
      "The left plant now seems closer to the right plant's old place. Greedy matching takes that closest pair "
      "first and leaves the wrong ID for the other plant. Optimal matching compares the pairs together.",
      "Not fixed. Greedy matching was kept on purpose. `compare_matching.py` measured {greedy}% wrong IDs for "
      "greedy and {optimal}% for optimal matching, for 2 identical plants 0.6 m apart without missed detections.")
def greedy_swaps_plants():
    house = one_room(left=("plant", (-0.3, 1), "green"), right=("plant", (0.3, 1), "green"))
    house.send(house.frame())
    house.look(lambda f: {**f, "pose": {**f["pose"], "x": f["pose"]["x"] + 0.35}})
    given = {(step, real): object_id for step, real, object_id in house.sightings}
    return [(f"ID of the {real} plant in frame 2", given[0, real], given[1, real]) for real in ("left", "right")]


@case("A red and a blue cup swap places close together",
      "A red and a blue cup stand 0.8 m apart and are seen once. They then swap places and are seen again.",
      "Each colour finds its own old position within the 1.0 m limit, so the move is taken for pose noise and "
      "averaged. Both averages end up halfway between the two places.",
      "Not fixed. It is listed as a known limit in `CLAUDE.md`. The IDs stay right, only the positions are wrong.")
def close_swap():
    house = one_room(red=("cup", (-0.4, 1), "red"), blue=("cup", (0.4, 1), "blue"))
    house.send(house.frame())
    house.objects["red"]["at"], house.objects["blue"]["at"] = (0.4, 1), (-0.4, 1)
    house.look()
    return [("position of the red cup", [0.4, 1.0], position(house.believed("red"))),
            ("position of the blue cup", [-0.4, 1.0], position(house.believed("blue")))]


@case("One frame has a far too large step number",
      "The robot stands in A. One frame arrives with step 999999 instead of 1. The robot then walks to B and looks "
      "around there, in 3 more good frames.",
      "The model accepts any larger step number, because steps may be skipped. After that, every real step is "
      "smaller than the last one, so the rule for old frames refuses it.",
      "Not fixed. A limit on how far a step may jump could catch it, but that is not built.")
def huge_step():
    house = House({"A": (0, 0), "B": (4, 0)}, [("A", "E", "B")], "A")
    house.put("bed", "bed", "A", (1, 1))
    house.put("lamp", "lamp", "B", (1, 1))
    house.send(house.frame())
    house.look(lambda f: {**f, "t": 999999})
    house.walk("E")
    house.look()
    house.look()
    model = house.model
    return [("room the robot is in", "B", model.current_room),
            ("good frames ignored afterwards", 0, len(model.ignored)),
            ("objects known", ["bed_1", "lamp_1"], list(model.objects))]


# ================================================================ bugs that were found and fixed
def model_at(commit):
    """WorldModel as it was at this commit, so that the old bug can really be run."""
    path = "round1/track3_spatial/starter/world_model.py"
    code = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=TRACK, capture_output=True, text=True, check=True)
    module = types.ModuleType("old_world_model")
    exec(compile(code.stdout, f"{path} at {commit}", "exec"), module.__dict__)
    return module.WorldModel()


def old_frame(model):
    for o in OBS[:18] + [OBS[4]]:  # steps 0 to 17, then step 4 again
        model.update_world_model(o)
    return model.current_room


def two_doorways(model):
    """A and B share two doorways. The first is found locked, then the robot walks through the second."""
    exits = {"A": ["N", "E"], "B": ["S", "W"]}
    story = [("A", None, None), ("B", "N", "success"), ("A", "S", "success"), ("A", "N", "failed"),
             ("B", "E", "success")]
    for step, (room, direction, status) in enumerate(story):
        model.update_world_model({
            "t": step, "location_id": room, "pose": {"x": 0, "y": 0, "heading": "N"}, "exits": exits[room],
            "last_action": direction and {"action": "MOVE_TO_ADJACENT_LOCATION", "direction": direction},
            "last_outcome": status and {"status": status, "reason": "door_locked" if status == "failed" else None}})
    return model.connection_between("A", "B")["passable"]


def old_relation(model):
    for o in OBS:
        model.update_world_model(o)
    return [(r["from"], r["type"], r["to"], r["source"], r["status"])
            for r in model.relation_between("cup", "saucer")["pairs"][0]["relations"]]


FIXED_BUGS = [
    ("An old frame moved the robot back", "220383d", old_frame,
     "The supplied steps 0 to 17, then step 4 again. Which room is the robot in?"),
    ("A locked doorway hid an open one", "fe26938", two_doorways,
     "Two doorways join A and B, one locked and one open. Is the way passable?"),
    ("The cup's old relation disappeared", "e9f52cd", old_relation,
     "All supplied steps. What is the relation between the cup and the saucer?")]


# ================================================================ the report
def quotes():
    """The numbers quoted above, read from where they were measured."""
    results = json.loads((TRACK / "outputs" / "results.json").read_text())
    wrong, runs = results["with_colour"]["rates"]["long_noisy_run: runs with any mistake"]
    output = subprocess.run([sys.executable, "tests/compare_matching.py"], cwd=TRACK, capture_output=True, text=True,
                            check=True).stdout
    # The first match is the block without missed detections.
    greedy, optimal = re.search(r"2 identical, 0\.6 m apart: greedy +([\d.]+) .*?optimal +([\d.]+) ", output).groups()
    return {"long_runs": f"{wrong} / {runs}", "greedy": greedy, "optimal": optimal}


def main():
    numbers, dropped, kept = quotes(), [], 0
    lines = ["# Failure cases", "", "Made by `python tests/failure_cases.py`. What the system did is read from the "
             "model after a real run. These cases do not change the rates in `results.md`.", ""]
    for c in CASES:
        rows = c["run"]()
        if all(should == did for _, should, did in rows):
            dropped.append(c["title"])
            continue
        kept += 1
        lines += [f"## {kept}. {c['title']}", "", f"**Input:** {c['given']}", "",
                  "| | What the system did | What it should have done |", "|---|---|---|"]
        lines += [f"| {what} | `{did}` | `{should}` |" for what, should, did in rows]
        lines += ["", f"**Why:** {c['why']}", "", f"**Fixed?** {c['fixed'].format(**numbers)}", ""]
    lines += ["Dropped because they did not fail: " + (", ".join(dropped) or "none") + ".", "",
              "# Bugs that were found and fixed", "",
              "Each one was run with the code just before the fix and with the fix.", "",
              "| Bug | Input | Before the fix | With the fix | Fixed in |", "|---|---|---|---|---|"]
    for title, commit, run, given in FIXED_BUGS:
        before, after = run(model_at(commit + "^")), run(model_at(commit))  # ^ is the commit just before
        lines.append(f"| {title} | {given} | `{before}` | `{after}` | `{commit}` |")
    text = "\n".join(lines) + "\n"
    (TRACK / "outputs" / "failure_cases.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
