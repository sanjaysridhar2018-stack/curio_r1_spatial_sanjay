"""Whole robot runs with known right answers.

    cd round1/track3_spatial && python tests/scenarios.py

Every right answer is worked out from the story, never from the model's output. The houses are our own.
Each detection carries the real object's name under "real". House.send() uses it for scoring and removes it
before the model sees the frame.
"""
import copy
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "starter"))
from world_model import WorldModel, to_world_xy  # noqa: E402

OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
HEADING = {"N": 90, "E": 0, "S": -90, "W": 180}
FALSE_POSITIVE = "(false positive)"
SCENARIOS = []


def scenario(checks, answer, why):
    """Registers a run. Its name is the function name."""
    def register(run):
        SCENARIOS.append({"name": run.__name__, "checks": checks, "answer": answer, "why": why, "run": run})
        return run
    return register


class House:
    """The real world: rooms, doorways and objects, a robot walking in it, and the model that watches."""
    use_colour = True  # evaluate.py sets this to False for the ablation

    def __init__(self, rooms, doors, start, seed=0, pose_noise=0.0):
        self.rooms = rooms          # name -> true (x, y) of the centre
        self.exits = {name: {} for name in rooms}
        for a, direction, b in doors:
            self.exits[a][direction] = b
            self.exits[b][OPPOSITE[direction]] = a
        self.locked = set()         # frozensets of two room names
        self.objects = {}           # real name -> label, colour, room, position in the room, hidden
        self.room, self.heading, self.step = start, "N", 0
        self.rng, self.pose_noise = random.Random(seed), pose_noise
        self.model = WorldModel(use_colour=self.use_colour)
        self.sightings = []         # (step, real name, object id the model gave it)
        self.results = []           # (what, right answer, model's answer)

    # ---------------------------------------------------------- the story
    def put(self, real, label, room, at, colour=None, hidden=False):
        self.objects[real] = {"label": label, "colour": colour, "room": room, "at": at, "hidden": hidden}

    def frame(self, action=None, outcome=None):
        """What the robot's camera and odometry report now."""
        x, y = self.rooms[self.room]
        pose = {"x": x + self.rng.gauss(0, self.pose_noise), "y": y + self.rng.gauss(0, self.pose_noise),
                "heading": self.heading}
        here = [(real, o) for real, o in self.objects.items() if o["room"] == self.room]
        self.rng.shuffle(here)
        detections = []
        for i, (real, o) in enumerate(here):
            dx, dy = o["at"]
            visible = not o["hidden"]
            detections.append({
                "real": real, "det_id": f"d{i}", "label": o["label"], "confidence": 0.9 if visible else 0.45,
                "bearing_deg": math.degrees(math.atan2(dy, dx)) - HEADING[self.heading],
                "distance_m": math.hypot(dx, dy), "partially_visible": o["hidden"], "relations": [],
                "attributes": {"color": o["colour"]} if visible and o["colour"] else {}})
        return {"t": self.step, "location_id": self.room, "pose": pose, "exits": sorted(self.exits[self.room]),
                "last_action": action, "last_outcome": outcome, "detections": detections}

    def look(self, change=None):
        self.step += 1
        return self.send(self.frame({"action": "EXPLORE"}, {"status": "success"}), change)

    def walk(self, directions, change=None):
        """Try one doorway per letter. A locked one keeps the robot where it is."""
        for direction in directions:
            self.step += 1
            target = self.exits[self.room][direction]
            outcome = {"status": "success"}
            if frozenset((self.room, target)) in self.locked:
                outcome = {"status": "failed", "reason": "door_locked"}
            else:
                self.room, self.heading = target, direction
            sent = self.send(self.frame({"action": "MOVE_TO_ADJACENT_LOCATION", "direction": direction}, outcome), change)
        return sent

    def lock(self, a, b, locked=True):
        (self.locked.add if locked else self.locked.discard)(frozenset((a, b)))

    # ---------------------------------------------------------- the model and the score
    def send(self, frame, change=None):
        """change(frame) can damage the frame, or return None when it is lost on the way."""
        if change:
            frame = change(frame)
            if frame is None:
                return None
        last_step = self.model.last_step
        shown = copy.deepcopy(frame)
        for d in shown["detections"]:
            del d["real"]  # the model must never see the answer
        self.model.update_world_model(shown)
        if last_step is None or frame["t"] > last_step:
            for obj in self.model.objects.values():
                for e in obj["history"]:
                    if e["step"] == frame["t"] and e["event"] == "seen":
                        self.score(frame, obj["id"], e)
        return frame

    def score(self, frame, object_id, sighting):
        """Which real object was behind this sighting? The one measured at exactly that position."""
        for d in frame["detections"]:
            xy = to_world_xy(frame["pose"], d["bearing_deg"], d["distance_m"])
            if d["label"] == sighting["label"] and math.dist(xy, sighting["xy"]) < 1e-9:
                self.sightings.append((frame["t"], d["real"], object_id))

    def ids(self):
        """-> {real name: set of the object ids it has at the end}"""
        found = {}
        for _, real, object_id in self.sightings:
            found.setdefault(real, set()).add(self.model.joined_ids.get(object_id, object_id))
        return found

    def id_mistakes(self):
        """-> one line per real object with several ids, and per id with several real objects."""
        ids = self.ids()
        mistakes = [f"{real} became {', '.join(sorted(found))}" for real, found in ids.items()
                    if len(found) > 1 or real == FALSE_POSITIVE]
        for object_id in sorted(set().union(*ids.values())):
            reals = sorted(real for real, found in ids.items() if object_id in found)
            if len(reals) > 1:
                mistakes.append(f"{object_id} mixes {', '.join(reals)}")
        return mistakes

    def believed(self, real):
        """-> the model's record of a real object, or None if it does not have exactly one id."""
        ids = self.ids().get(real, set())
        return self.model.objects.get(next(iter(ids))) if len(ids) == 1 else None

    def believed_room(self, real):
        obj = self.believed(real)
        return obj and obj["location"]

    def expect(self, what, right, model_says):
        self.results.append((what, right, model_says))

    def failures(self):
        return [r for r in self.results if r[1] != r[2]]


def hub(**options):
    """A hall H with four rooms around it: A north, B east, C south, D west. Every room has its own furniture."""
    house = House({"H": (0, 0), "A": (0, 4), "B": (4, 0), "C": (0, -4), "D": (-4, 0)},
                  [("H", "N", "A"), ("H", "E", "B"), ("H", "S", "C"), ("H", "W", "D")], "H", **options)
    for room, label in (("H", "mat"), ("A", "bed"), ("B", "sofa"), ("C", "fridge"), ("D", "desk")):
        house.put(label, label, room, (-1.5, 1.5))
    return house


def ring():
    """A south-west, B south-east, C north-east, D north-west. Each room leads to the next, and D back to A."""
    return House({"A": (0, 0), "B": (4, 0), "C": (4, 4), "D": (0, 4)},
                 [("A", "E", "B"), ("B", "N", "C"), ("C", "W", "D"), ("D", "S", "A")], "A")


def changes(model, word):
    return [(c["step"], c["what"]) for c in model.changes if word in c["what"]]


def route(model, a, b):
    found = model.shortest_known_route(a, b)
    return found and found["rooms"]


# ================================================================ the scenarios
@scenario("A doorway's belief follows the newest evidence, and no old evidence is lost.",
          "open, blocked, open, blocked. Three changes. All four attempts in the history. No route at the end.",
          "The robot walks through, finds it locked, walks back once it is unlocked, then finds it locked again.")
def doorway_open_locked_open_locked():
    house = House({"A": (0, 0), "B": (0, 4)}, [("A", "N", "B")], "A")
    model, states = house.model, []
    house.send(house.frame())
    for direction, locked in (("N", False), ("S", True), ("S", False), ("N", True)):  # steps 1 to 4
        house.lock("A", "B", locked)
        house.walk(direction)
        states.append(model.connection_between("A", "B")["door"]["state"])
    door = model.connection_between("A", "B")
    house.expect("state after steps 1-4", ["open", "blocked", "open", "blocked"], states)
    house.expect("changes", [(2, "doorway locked"), (3, "doorway opened"), (4, "doorway locked")],
                 changes(model, "doorway"))
    house.expect("attempts in history", [(1, "crossed"), (2, "failed"), (3, "crossed"), (4, "failed")],
                 [(e["step"], e["event"]) for e in door["door"]["history"] if e["event"] in ("crossed", "failed")])
    house.expect("connected, passable", (True, False), (door["connected"], door["passable"]))
    house.expect("route A to B", None, route(model, "A", "B"))
    return house


@scenario("Routes use only doorways that are open now, and take the fewest hops.",
          "A-B, then A-D-C-B, then no route. Only D can still be reached from A.",
          "In a ring there are two ways round. Locking A-B leaves the long way, locking C-D as well leaves none.")
def ring_detour_then_no_route():
    house = ring()
    house.send(house.frame())
    house.walk("ENWS")  # once around, back in A
    house.expect("route with every doorway open", ["A", "B"], route(house.model, "A", "B"))
    house.lock("A", "B")
    house.walk("E")
    house.expect("route after A-B is found locked", ["A", "D", "C", "B"], route(house.model, "A", "B"))
    house.lock("C", "D")
    house.walk("NE")  # to D, then try the doorway to C
    house.expect("route after C-D is found locked", None, route(house.model, "A", "B"))
    house.expect("reachable from A", ["D"], house.model.reachable_rooms("A"))
    return house


@scenario("Evidence from both sides ends up in one doorway record.",
          "Before the crossing the model cannot know that A north and D south are the same. After it: one open "
          "doorway that still remembers being locked at step 1, and four doorways in total.",
          "The robot finds A north locked, goes round the ring to D, and walks through the same doorway from D.")
def locked_from_one_side_crossed_from_the_other():
    house, model = ring(), None
    model = house.model
    house.send(house.frame())
    house.lock("A", "D")
    house.walk("N")    # step 1: locked
    house.walk("ENW")  # steps 2 to 4: round to D
    house.expect("A-D before the crossing", None, model.connection_between("A", "D")["connected"])
    house.lock("A", "D", False)
    house.walk("S")    # step 5: from D into A
    answer = model.connection_between("A", "D")
    house.expect("connected, passable after it", (True, True), (answer["connected"], answer["passable"]))
    house.expect("number of doorways", 4, len(model.doors))
    house.expect("failed attempts kept", [(1, "A", "door_locked")],
                 [(e["step"], e["from"], e["reason"]) for e in answer.get("door", {"history": []})["history"]
                  if e["event"] == "failed"])
    house.expect("changes", [(5, "doorway opened")], changes(model, "doorway"))
    return house


@scenario("Rooms are linked only by moves the model really saw.",
          "After the lost frame B-C is unknown. RETURN adds no doorway. Walking A-B-C again links both.",
          "The frame of the move from B to C is lost, so nothing shows which doorway led to C. RETURN then jumps "
          "from C past B to A, which does not make C and A neighbours.")
def dropped_frame_then_return():
    house = House({"A": (0, 0), "B": (0, 4), "C": (0, 8)}, [("A", "N", "B"), ("B", "N", "C")], "A")
    model = house.model
    house.send(house.frame())
    house.walk("N")                              # step 1: in B
    house.walk("N", change=lambda frame: None)   # step 2: in C, but the frame is lost
    house.look()                                 # step 3: still in C
    house.expect("B-C after the lost frame", None, model.connection_between("B", "C")["connected"])
    records = len(model.doors)
    house.step, house.room, house.heading = house.step + 2, "A", "S"  # RETURN costs one action per room
    house.send(house.frame({"action": "RETURN"}, {"status": "success", "hops": 2, "route": ["C", "B", "A"]}))
    house.expect("room after RETURN", "A", model.current_room)
    house.expect("doorway records added by RETURN", 0, len(model.doors) - records)
    house.expect("A-C neighbours", False, model.connection_between("A", "C")["connected"])
    house.expect("route A to C", None, route(model, "A", "C"))
    house.walk("NN")                             # steps 6 and 7
    house.expect("route after walking it", ["A", "B", "C"], route(model, "A", "C"))
    house.expect("number of doorways", 2, len(model.doors))
    return house


@scenario("A moved object keeps its ID, and an identical one elsewhere is not mixed up with it.",
          "Two red cups. The moving one was in A, B and C, and is in C. The other one never left D.",
          "Both cups are confirmed in their own rooms at first. Then the robot finds the old room empty before it "
          "finds the cup in the next room, twice, while D's cup is never missing.")
def red_cup_moves_twice_beside_an_identical_cup():
    house = hub()
    house.put("moving cup", "cup", "A", (1, 1), "red")
    house.put("staying cup", "cup", "D", (1, 1), "red")
    house.send(house.frame())
    house.walk("NSWENS")   # A, hall, D, hall, A again, hall
    house.objects["moving cup"]["room"] = "B"
    house.walk("NSEW")     # A: gone. B: there. Hall
    house.objects["moving cup"]["room"] = "C"
    house.walk("EWSN")     # B: gone. C: there. Hall
    house.walk("W")        # D: still there
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("number of cups", 2, sum(o["label"] == "cup" for o in house.model.objects.values()))
    house.expect("where the cups are", ("C", "D"),
                 (house.believed_room("moving cup"), house.believed_room("staying cup")))
    moving = house.believed("moving cup")
    house.expect("rooms in the moving cup's history", ["A", "B", "C"],
                 moving and list(dict.fromkeys(e["location"] for e in moving["history"] if e["event"] == "seen")))
    return house


@scenario("A cup seen in a new room first is linked, then joined once its old room turns out to be empty.",
          "Doubt after B: the cup in B may be the one from A. One cup, in B, after A is rechecked.",
          "There is one cup in the story. In B the robot cannot know yet whether A still has its cup.")
def cup_found_before_old_room_is_rechecked():
    house = hub()
    house.put("cup", "cup", "A", (1, 1), "red")
    house.send(house.frame())
    house.walk("NS")   # A, hall
    house.objects["cup"]["room"] = "B"
    house.walk("E")    # B: a red cup
    seen = house.model.last_seen("cup", color="red")
    house.expect("doubt while A is unchecked", ("B", 1), (seen["location"], len(seen["maybe_same_as"])))
    house.walk("WN")   # hall, A: no cup
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("number of cups", 1, sum(o["label"] == "cup" for o in house.model.objects.values()))
    house.expect("where the cup is", "B", house.believed_room("cup"))
    house.expect("last seen step", 3, house.model.last_seen("cup", color="red")["last_seen_step"])
    return house


@scenario("Matching keeps two identical objects apart when the pose is noisy and the order is shuffled.",
          "Two plants. Each keeps one ID in all 10 frames, and its average is within 0.2 m of its true place.",
          "The plants are 1.6 m apart and never move. Averaging 10 frames shrinks a 0.15 m error to about 0.05 m.")
def two_identical_plants_with_noise():
    house = House({"A": (0, 0)}, [], "A", seed=7, pose_noise=0.15)
    house.put("left plant", "plant", "A", (-0.8, 1), "green")
    house.put("right plant", "plant", "A", (0.8, 1), "green")
    house.send(house.frame())
    for _ in range(9):
        house.look()
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("number of objects", 2, len(house.model.objects))
    for real in ("left plant", "right plant"):
        obj = house.believed(real)
        house.expect(f"{real}: sightings, near its true place", (10, True),
                     obj and (obj["xy_count"], math.dist(obj["xy"], house.objects[real]["at"]) < 0.2))
    return house


@scenario("Colour keeps two cups apart when they swap places.",
          "Two cups. Each colour keeps its ID and is now exactly where the other one was.",
          "The cups are 2 m apart, more than the 1.0 m limit, so each one really moved within the room.")
def red_and_blue_cup_swap():
    house = House({"A": (0, 0)}, [], "A")
    house.put("red cup", "cup", "A", (-1, 1), "red")
    house.put("blue cup", "cup", "A", (1, 1), "blue")
    house.send(house.frame())
    house.look()
    house.objects["red cup"]["at"], house.objects["blue cup"]["at"] = (1, 1), (-1, 1)
    house.look()
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("number of objects", 2, len(house.model.objects))
    for real, right in (("red cup", [1, 1]), ("blue cup", [-1, 1])):
        obj = house.believed(real)
        house.expect(f"{real}: position", right, obj and [round(v, 6) for v in obj["xy"]])
    house.expect("changes", ["object moved", "object moved"], [w for _, w in changes(house.model, "moved")])
    return house


@scenario("One cup stays one object while it is hidden, revealed and moved.",
          "One cup. Colour unknown at step 0, red after the inspection, and in C at the end with the same ID.",
          "INSPECT shows the hidden cup's colour. The robot then finds A empty before it finds the red cup in C.")
def hidden_cup_inspected_then_moved():
    house = House({"A": (0, 0), "B": (4, 0), "C": (8, 0)}, [("A", "E", "B"), ("B", "E", "C")], "A")
    house.put("cup", "cup", "A", (1, 1), "red", hidden=True)
    house.put("bed", "bed", "A", (-1, 1))
    house.put("lamp", "lamp", "C", (-1, 1))
    house.send(house.frame())
    cup = house.believed("cup")
    house.expect("hidden cup at step 0: colour, hidden", (None, True),
                 cup and (cup["state"]["attributes"].get("color"), cup["state"]["partially_visible"]))
    house.objects["cup"]["hidden"] = False
    house.step += 1    # step 1
    house.send(house.frame({"action": "INSPECT", "target": "d0"}, {"status": "success"}))
    house.expect("red cup known after INSPECT", "A", (house.model.last_seen("cup", color="red") or {}).get("location"))
    house.walk("E")    # B
    house.objects["cup"]["room"] = "C"
    house.walk("WEE")  # A: gone. B. C: there
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("number of cups", 1, sum(o["label"] == "cup" for o in house.model.objects.values()))
    house.expect("where the cup is", "C", house.believed_room("cup"))
    return house


@scenario("Identity survives long runs with noisy vision, in 20 houses with seeds 0-19 and 200 frames each.",
          "In every run: 10 objects, no ID mistakes, no object moved, and each object's true label and room.",
          "Nothing moves in this story. Every false positive, missed detection and mix-up is a camera error.")
def long_noisy_run(seeds=range(20)):
    total = None
    for seed in seeds:
        house = hub(seed=seed, pose_noise=0.15)
        house.put("red cup", "cup", "A", (1, 1), "red")
        house.put("other red cup", "cup", "D", (1, 1), "red")  # identical, in another room
        house.put("blue cup", "cup", "B", (1, 1), "blue")
        house.put("white mug", "mug", "C", (1, 1), "white")
        house.put("plant", "plant", "H", (1, 1), "green")
        rng = random.Random(1000 + seed)

        def noisy(frame):
            kept = [d for d in frame["detections"] if rng.random() >= 0.10]      # 10% missed
            for d in kept:
                if d["label"] == "cup" and rng.random() < 0.15:                  # as in noisy mode
                    d["label"] = "mug"
            if rng.random() < 0.20:                                              # as in noisy mode
                kept.append({"real": FALSE_POSITIVE, "det_id": "f0", "label": rng.choice(["cup", "bowl", "bottle"]),
                             "confidence": rng.uniform(0.20, 0.45), "bearing_deg": rng.uniform(-170, 170),
                             "distance_m": rng.uniform(0.5, 2.0), "partially_visible": False, "attributes": {},
                             "relations": []})
            return {**frame, "detections": kept}

        house.send(house.frame(), noisy)
        for _ in range(199):
            if rng.random() < 0.3:
                house.look(noisy)
            else:
                house.walk(rng.choice(sorted(house.exits[house.room])), noisy)
        if total is None:
            total = house  # collect the results of all 20 runs in the first house
        total.expect(f"seed {seed}: ID mistakes", [], house.id_mistakes())
        total.expect(f"seed {seed}: number of objects", 10, len(house.model.objects))
        total.expect(f"seed {seed}: objects moved", [], changes(house.model, "moved"))
        for real, o in house.objects.items():
            obj = house.believed(real)
            if obj:  # otherwise it is already counted as an ID mistake
                total.expect(f"seed {seed}: {real}: label, room", (o["label"], o["room"]), (obj["label"], obj["location"]))
    return total


@scenario("Bad frames change nothing they should not, and the good frames around them still count.",
          "Two rooms joined by one open doorway. Cup seen at 0 and 5, bed at 0, 2 and 5, lamp at 4. Nothing "
          "missing. Five things ignored, in order.",
          "Without a pose, objects cannot be placed, but the move still links the rooms. A NaN distance loses only "
          "the cup's sighting. The duplicate and the old frame carry nothing new.")
def bad_frames_in_a_normal_run():
    house = House({"A": (0, 0), "B": (4, 0)}, [("A", "E", "B")], "A")
    house.put("cup", "cup", "A", (1, 1), "red")
    house.put("bed", "bed", "A", (-1, 1))
    house.put("lamp", "lamp", "B", (1, 1))

    def no_pose(frame):
        return {k: v for k, v in frame.items() if k != "pose"}

    def nan_cup(frame):
        for d in frame["detections"]:
            if d["real"] == "cup":
                d["distance_m"] = float("nan")
        return frame

    first = house.send(house.frame())    # step 0
    house.look(no_pose)                  # step 1
    second = house.look(nan_cup)         # step 2
    house.send(second)                   # step 2 again
    house.walk("E", no_pose)             # step 3: into B
    house.send(first)                    # step 0, very late
    house.look()                         # step 4: still in B
    house.walk("W")                      # step 5: back in A
    model = house.model
    house.expect("room at the end", "A", model.current_room)
    house.expect("A-B connected, passable, doorways", (True, True, 1),
                 (*[model.connection_between("A", "B")[k] for k in ("connected", "passable")], len(model.doors)))
    house.expect("sightings", {"cup": [0, 5], "bed": [0, 2, 5], "lamp": [4]},
                 {real: [s for s, r, _ in house.sightings if r == real] for real in ("cup", "bed", "lamp")})
    house.expect("ID mistakes", [], house.id_mistakes())
    house.expect("changes", [], model.changes)
    right = [(1, "pose"), (2, "distance_m"), (2, "duplicate"), (3, "pose"), (0, "older")]
    house.expect("what was ignored", right,
                 [(i["step"], next((word for _, word in right if word in i["reason"]), i["reason"]))
                  for i in model.ignored])
    return house


@scenario("BFS gives the fewest hops, checked against another algorithm on 200 random houses.",
          "For every pair of rooms: the same number of hops as Floyd-Warshall, or no route in both. Every route "
          "uses only doorways whose last attempt succeeded, and its directions lead to the right room.",
          "Floyd-Warshall runs on the story's own notes of each attempt: crossed is open, locked is blocked, and "
          "never tried is unknown, which must not be used.")
def bfs_against_floyd_warshall():
    collected, pairs, tried = None, 0, {"open": 0, "locked": 0, "unknown": 0}
    wrong_hops, wrong_routes = [], []
    for seed in range(200):
        rng = random.Random(seed)
        size = rng.randint(2, 4)
        rooms = {f"R{x}{y}": (4 * x, 4 * y) for x in range(size) for y in range(size)}
        doors = [(f"R{x}{y}", d, f"R{x + dx}{y + dy}") for x in range(size) for y in range(size)
                 for d, dx, dy in (("E", 1, 0), ("N", 0, 1))
                 if f"R{x + dx}{y + dy}" in rooms and rng.random() < 0.8]
        house = House(rooms, doors, "R00", seed=seed)
        house.send(house.frame())
        last_attempt = {}  # frozenset of two rooms -> "open" or "locked", written down by the story
        for _ in range(rng.randint(5, 60)):
            exits = sorted(house.exits[house.room])
            if not exits:
                break
            direction = rng.choice(exits)
            a, b = house.room, house.exits[house.room][direction]
            locked = rng.random() < 0.3
            house.lock(a, b, locked)
            house.walk(direction)
            last_attempt[frozenset((a, b))] = "locked" if locked else "open"
        for a, _, b in doors:
            tried[last_attempt.get(frozenset((a, b)), "unknown")] += 1

        # Floyd-Warshall: allow one more room as a stop on the way each time.
        hops = {(a, b): 0 if a == b else 1 if last_attempt.get(frozenset((a, b))) == "open" else math.inf
                for a in rooms for b in rooms}
        for stop in rooms:
            for a in rooms:
                for b in rooms:
                    hops[a, b] = min(hops[a, b], hops[a, stop] + hops[stop, b])

        visited = house.model.rooms
        for a in rooms:
            for b in rooms:
                pairs += 1
                found = house.model.shortest_known_route(a, b)
                right = None if hops[a, b] == math.inf or a not in visited else hops[a, b]
                if (found and len(found["directions"])) != right and not (found and right == 0 == len(found["directions"])):
                    wrong_hops.append((seed, a, b, right, found and len(found["directions"])))
                if found:  # follow the directions through the real house
                    here, fine = a, True
                    for direction in found["directions"]:
                        there = house.exits[here].get(direction)
                        fine = fine and last_attempt.get(frozenset((here, there))) == "open"
                        here = there
                    if here != b or not fine:
                        wrong_routes.append((seed, a, b, found["directions"]))
        collected = collected or house
    collected.expect("pairs with the wrong number of hops", [], wrong_hops)
    collected.expect("routes that do not work", [], wrong_routes)
    collected.expect("the houses had open, locked and unknown doorways", True, all(tried.values()))
    collected.note = f"{pairs} pairs of rooms, doorways: {tried}"
    return collected


def main():
    failed = 0
    for number, s in enumerate(SCENARIOS, start=1):
        house = s["run"]()
        failures = house.failures()
        failed += bool(failures)
        print(f"\n{number}. {s['name']}: {'FAILED' if failures else 'ok'} "
              f"({len(house.results) - len(failures)} of {len(house.results)} checks right)")
        print(f"   checks: {s['checks']}\n   right answer: {s['answer']}\n   why: {s['why']}")
        if hasattr(house, "note"):
            print(f"   note: {house.note}")
        for what, right, model_says in failures:
            print(f"   FAILED {what}\n      right answer: {right}\n      model says:   {model_says}")
    print(f"\n{len(SCENARIOS) - failed} of {len(SCENARIOS)} scenarios ok")


if __name__ == "__main__":
    main()
