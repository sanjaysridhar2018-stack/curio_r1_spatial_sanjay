"""Track 3 starter. Coordinate maths and replay are done. The world model is yours.

Keep update_world_model / get_spatial_context / get_map for Round 2.
Store each object with separate identity, location, state and relations, e.g.
    {"id": "cup_A", "label": "cup", "location": "R4", "xy": [4.1, 8.8],
     "state": {"partially_visible": False, "attributes": {"color": "red"}},
     "relations": [("next_to", "saucer_B")], "last_seen_step": 7,
     "status": "known", "history": [...]}
"""
import copy
import math
from collections import deque

DIRECTIONS = ("N", "E", "S", "W")
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
HEADING_DEG = {"N": 90.0, "E": 0.0, "S": -90.0, "W": 180.0}


def to_world_xy(pose, bearing_deg, distance_m):
    """Detection (relative to the agent) -> world x, y in metres. North = +y, bearing positive = left."""
    a = math.radians(HEADING_DEG[pose["heading"]] + bearing_deg)
    return pose["x"] + distance_m * math.cos(a), pose["y"] + distance_m * math.sin(a)


def as_dict(value):
    """Bad input can put anything in a field. Treat whatever is not a dict as an empty one."""
    return value if isinstance(value, dict) else {}


def valid_pose(pose):
    """x and y must be real numbers (not NaN or infinity) and the heading one of N, E, S, W."""
    pose = as_dict(pose)
    numbers = [pose.get("x"), pose.get("y")]
    return pose.get("heading") in DIRECTIONS and all(type(n) in (int, float) and math.isfinite(n) for n in numbers)


class WorldModel:
    def __init__(self):
        self.snapshots = {}  # step -> copy of get_map(), handy for before/after demos
        self.rooms = {}      # room id -> visited room; its exits point to door ids
        self.doors = {}      # door id -> one record shared by the rooms on both sides
        self.current_room = None
        self.last_step = None
        self.ignored = []    # every frame, or part of a frame, that we refused, and why

    # ---------------------------------------------------------- Round 2 API
    def update_world_model(self, observation):
        # 1. Check the whole frame first, before changing anything.
        observation = as_dict(observation)
        # Supplied data uses "t", the simulator uses "step".
        step = observation.get("step", observation.get("t"))
        room = observation.get("location_id")
        problem = self._frame_problem(step, room)
        if problem:
            self._ignore(step, room, problem)
            return
        exits, all_readable = self._read_exits(observation.get("exits"), step, room)

        # 2. Update the room.
        # If a step was skipped we do not know which room the robot came from.
        previous = self.current_room if self.last_step is not None and step == self.last_step + 1 else None
        self._see_room(room, exits, step)
        if all_readable:
            self.rooms[room]["exits_complete"] = True  # one clean list is enough to know every exit
        if valid_pose(observation.get("pose")):
            self._average_pose(self.rooms[room], observation["pose"])
        else:
            self._ignore(step, room, "pose is missing or invalid")

        # 3. Update the doorways.
        action, outcome = as_dict(observation.get("last_action")), as_dict(observation.get("last_outcome"))
        # Only this action can change a doorway. RETURN may jump several rooms, so it is left out.
        if action.get("action") == "MOVE_TO_ADJACENT_LOCATION":
            direction = action.get("direction")
            if direction not in DIRECTIONS:
                self._ignore(step, room, f"move has an invalid direction: {direction!r}")
            elif outcome.get("status") == "failed":
                self._failed_move(room, direction, outcome.get("reason"), step)
            elif outcome.get("status") == "success" and previous not in (None, room):
                self._crossed(previous, direction, room, step)
        for direction, labels in as_dict(outcome.get("glimpses")).items():
            if direction in DIRECTIONS and isinstance(labels, list):
                door = self._door(room, direction, step)
                door["glimpses"].append({"step": step, "from": room, "labels": list(labels)})
            else:
                self._ignore(step, room, f"invalid glimpse through exit {direction!r}")

        self.current_room = room
        self.last_step = step

    def get_spatial_context(self, location):
        """-> neighbours (with status), objects here, relations, unknown exits"""
        raise NotImplementedError

    def get_map(self):
        # A doorway with one known side must lead somewhere: that room is inferred, not visited.
        inferred = {}
        for door_id, door in self.doors.items():
            if len(door["sides"]) == 1:
                inferred["beyond " + door_id] = {"status": "inferred", "door": door_id,
                                                 "source": door["history"][0]["step"], "glimpses": door["glimpses"]}
        # Return a copy so that callers cannot change our beliefs.
        return copy.deepcopy({"step": self.last_step, "current_room": self.current_room, "rooms": self.rooms,
                              "doors": self.doors, "inferred_rooms": inferred, "ignored": self.ignored})

    # ---------------------------------------------------------- bad input
    def _ignore(self, step, room, reason):
        self.ignored.append({"step": step, "location": room, "last_step": self.last_step, "reason": reason})

    def _frame_problem(self, step, room):
        """-> why the whole frame must be ignored, or None if it can be used."""
        if type(step) is not int or step < 0:  # type(), because isinstance(True, int) is True
            return "step is missing or invalid"
        if not isinstance(room, str) or not room:
            return "location_id is missing or invalid"
        # An old or repeated observation must not move the robot back or count evidence twice.
        if self.last_step is not None and step <= self.last_step:
            return "duplicate step" if step == self.last_step else "older than the last step"
        return None

    def _read_exits(self, exits, step, room):
        """-> (valid directions, whether every exit was readable).
        Supplied data: "N". Simulator: {"direction": "N", "doorway": true}."""
        if not isinstance(exits, list):
            self._ignore(step, room, "exits is missing or not a list")
            return [], False
        directions, all_readable = [], True
        for e in exits:
            direction = e.get("direction") if isinstance(e, dict) else e
            if direction not in DIRECTIONS:
                self._ignore(step, room, f"invalid exit: {e!r}")
                all_readable = False
            elif not isinstance(e, dict) or e.get("doorway", True):
                directions.append(direction)
        return directions, all_readable

    # ---------------------------------------------------------- rooms and doorways
    def _see_room(self, room, exits, step):
        if room not in self.rooms:
            # xy stays None until the first valid pose.
            self.rooms[room] = {"id": room, "status": "known", "first_seen_step": step, "xy": None,
                                "pose_count": 0, "exits": {}, "exits_complete": False, "history": []}
        self.rooms[room]["last_seen_step"] = step
        for direction in exits:
            self._door(room, direction, step)

    def _average_pose(self, room, pose):
        """Poses are noisy, so a room's position is the running average of every pose recorded in it."""
        n = room["pose_count"]
        old_x, old_y = room["xy"] or (0.0, 0.0)
        room["xy"] = [(old_x * n + pose["x"]) / (n + 1), (old_y * n + pose["y"]) / (n + 1)]
        room["pose_count"] = n + 1

    def _door(self, room, direction, step):
        """Find the doorway on this side of the room, or create it as untried."""
        exits = self.rooms[room]["exits"]
        if direction not in exits:
            door_id = f"{room}:{direction}"  # named after the side seen first
            exits[direction] = door_id
            self.doors[door_id] = {
                "id": door_id, "sides": {room: direction}, "state": "unknown", "status": "unknown", "source": step,
                "glimpses": [], "history": [{"step": step, "event": "seen", "from": room, "direction": direction}]}
        return self.doors[exits[direction]]

    def _set_state(self, door, state, event):
        """Change the current belief. If it overturns an older one, keep the old one in the history."""
        if door["state"] not in ("unknown", state):
            event["overturned"] = {"state": door["state"], "source": door["source"], "status": "contradicted"}
        door.update(state=state, status="known", source=event["step"])
        door["history"].append(event)

    def _failed_move(self, room, direction, reason, step):
        # The robot did not move, so the doorway it tried belongs to the room it is in now.
        event = {"step": step, "event": "failed", "from": room, "direction": direction, "reason": reason}
        if direction not in self.rooms[room]["exits"]:
            self.rooms[room]["history"].append(event)  # there is no doorway to attach it to
        elif reason == "door_locked":
            self._set_state(self._door(room, direction, step), "blocked", event)
        else:
            self._door(room, direction, step)["history"].append(event)

    def _crossed(self, a, direction, b, step):
        """The robot walked from a to b. Leaving by N means arriving through b's S side."""
        event = {"step": step, "event": "crossed", "from": a, "to": b, "direction": direction}
        door, far = self._door(a, direction, step), self._door(b, OPPOSITE[direction], step)
        if door is not far:
            if len(door["sides"]) > 1 or len(far["sides"]) > 1:
                # One of them already leads to another room. Record the clash, do not guess.
                event["event"] = "conflict"
                door["history"].append(event)
                far["history"].append(dict(event))
                return
            door = self._merge(door, far, step)
        self._set_state(door, "open", event)

    def _merge(self, one, two, step):
        """Two half-known doorways are the same one. Keep the evidence and the state of both."""
        keep, drop = sorted((one, two), key=lambda d: d["history"][0]["step"])
        before = {d["id"]: {"state": d["state"], "source": d["source"]} for d in (keep, drop)}
        # The merged belief is the newest one that is not "unknown".
        if drop["state"] != "unknown" and (keep["state"] == "unknown" or drop["source"] > keep["source"]):
            keep.update(state=drop["state"], status=drop["status"], source=drop["source"])
        for key in ("glimpses", "history"):
            keep[key] = sorted(keep[key] + drop[key], key=lambda e: e["step"])
        keep["history"].append({"step": step, "event": "merged", "before": before})
        for room, direction in drop["sides"].items():
            keep["sides"][room] = direction
            self.rooms[room]["exits"][direction] = keep["id"]
        del self.doors[drop["id"]]
        return keep

    def _other_side(self, door, room):
        return next((r for r in door["sides"] if r != room), None)

    def _routes_from(self, start):
        """BFS through open doorways -> {room: route}. The first route found is a shortest one."""
        if start not in self.rooms:
            return {}
        routes = {start: {"rooms": [start], "directions": []}}
        queue = deque([start])
        while queue:
            room = queue.popleft()
            for direction, door_id in self.rooms[room]["exits"].items():
                door = self.doors[door_id]
                nxt = self._other_side(door, room)
                if door["state"] == "open" and nxt not in routes:
                    routes[nxt] = {"rooms": routes[room]["rooms"] + [nxt],
                                   "directions": routes[room]["directions"] + [direction]}
                    queue.append(nxt)
        return routes

    # ---------------------------------------------------------- reasoning queries
    def relation_between(self, obj_a, obj_b):
        raise NotImplementedError

    def connection_between(self, room_a, room_b):
        """-> the doorway joining two rooms directly, and whether the robot can walk through it now.
        "connected" and "passable" are None when we cannot tell."""
        doors = [d for d in self.doors.values() if room_a != room_b and set(d["sides"]) == {room_a, room_b}]
        if doors:
            # Two rooms can share several doorways. One open doorway is enough, so prefer it.
            best = min(doors, key=lambda d: ("open", "unknown", "blocked").index(d["state"]))
            passable = {"open": True, "blocked": False, "unknown": None}[best["state"]]
            return {"connected": True, "passable": passable, "door": copy.deepcopy(best),
                    "all_doors": [d["id"] for d in doors]}
        # If we know where every exit of one room leads, a direct doorway is ruled out.
        for room in (room_a, room_b):
            if room not in self.rooms or not self.rooms[room]["exits_complete"]:
                continue
            if all(len(self.doors[d]["sides"]) == 2 for d in self.rooms[room]["exits"].values()):
                return {"connected": False, "passable": False, "status": "inferred",
                        "source": self.rooms[room]["last_seen_step"],
                        "reason": f"every exit of {room} leads to another room"}
        return {"connected": None, "passable": None, "status": "unknown", "source": self.last_step,
                "reason": "no doorway seen between them, but some exits are untried"}

    def reachable_rooms(self, start):
        """Rooms reachable using connections known to be open. The start itself is left out."""
        return sorted(room for room in self._routes_from(start) if room != start)

    def shortest_known_route(self, room_a, room_b):
        """-> {"rooms": [...], "directions": [...]}, or None if no open route is known."""
        return self._routes_from(room_a).get(room_b)

    def unverified_connections(self):
        """Doorways seen but never walked through."""
        found = []
        for door in self.doors.values():
            if not any(e["event"] == "crossed" for e in door["history"]):
                room, direction = next(iter(door["sides"].items()))
                found.append({"door": door["id"], "from": room, "direction": direction, "state": door["state"],
                              "status": door["status"], "source": door["source"],
                              "glimpses": copy.deepcopy(door["glimpses"])})
        return found

    def last_seen(self, label, **attributes):
        """-> where an object was last observed, when, and with what confidence"""
        raise NotImplementedError

    def promising_unexplored(self):
        """Unexplored places worth a visit, each with a reason (curiosity hook)."""
        raise NotImplementedError
