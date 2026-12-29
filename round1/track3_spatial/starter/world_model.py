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
from collections import Counter, deque

DIRECTIONS = ("N", "E", "S", "W")
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
MATCH_LIMIT_M = 1.0      # the same object can shift this much between frames, because poses are noisy
DUPLICATE_LIMIT_M = 0.3  # closer than this within one frame counts as one object
MIN_CONFIDENCE = 0.5     # less certain detections are ignored, unless the object is partly hidden
HEADING_DEG = {"N": 90.0, "E": 0.0, "S": -90.0, "W": 180.0}


def to_world_xy(pose, bearing_deg, distance_m):
    """Detection (relative to the agent) -> world x, y in metres. North = +y, bearing positive = left."""
    a = math.radians(HEADING_DEG[pose["heading"]] + bearing_deg)
    return pose["x"] + distance_m * math.cos(a), pose["y"] + distance_m * math.sin(a)


def as_dict(value):
    """Bad input can put anything in a field. Treat whatever is not a dict as an empty one."""
    return value if isinstance(value, dict) else {}


def is_number(value):
    """A real number: not NaN, not infinity, and not True or False."""
    return type(value) in (int, float) and math.isfinite(value)


def valid_pose(pose):
    """x and y must be real numbers and the heading one of N, E, S, W."""
    pose = as_dict(pose)
    return pose.get("heading") in DIRECTIONS and is_number(pose.get("x")) and is_number(pose.get("y"))


def detection_problem(d):
    """-> why a detection must be ignored, or None if it can be used."""
    if not isinstance(d.get("label"), str) or not d["label"]:
        return "label is missing or invalid"
    if not is_number(d.get("bearing_deg")):
        return "bearing_deg is missing or invalid"
    if not is_number(d.get("distance_m")) or d["distance_m"] < 0:
        return "distance_m is missing or invalid"
    if not is_number(d.get("confidence")) or not 0 <= d["confidence"] <= 1:
        return "confidence is missing or invalid"
    if d["confidence"] < MIN_CONFIDENCE and d.get("partially_visible") is not True:
        return "low confidence"
    return None


def same_kind(label_a, label_b):
    """Equal labels, or a cup and a mug, because noisy vision confuses those two."""
    return label_a == label_b or {label_a, label_b} == {"cup", "mug"}


class WorldModel:
    def __init__(self, use_colour=True):
        self.use_colour = use_colour  # False ignores colour in every matching decision (for the ablation)
        self.snapshots = {}  # step -> copy of get_map(), handy for before/after demos
        self.rooms = {}      # room id -> visited room; its exits point to door ids
        self.doors = {}      # door id -> one record shared by the rooms on both sides
        self.objects = {}    # object id -> one record per real object, as far as we can tell
        self.joined_ids = {}  # removed object id -> the id it was joined into
        self.changes = []    # what changed, with the old and new belief and the evidence steps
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
        pose_ok = valid_pose(observation.get("pose"))
        if pose_ok:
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

        # 4. Update the objects. Without a pose we cannot place them. Without detections we learn nothing.
        if pose_ok and "detections" in observation:
            self._see_objects(observation["detections"], observation["pose"], step, room)

        self.current_room = room
        self.last_step = step

    def get_spatial_context(self, location):
        """-> neighbours (with status), objects here, relations, unknown exits"""
        context = {"location": location, "status": "unknown", "neighbours": [], "unknown_exits": [], "objects": [],
                   "missing_objects": [], "relations": []}
        if location not in self.rooms:
            return context  # never visited, so we know nothing about it
        room = self.rooms[location]
        context.update(status="known", source=room["last_seen_step"])
        for direction, door_id in room["exits"].items():
            door = self.doors[door_id]
            other_room = self._other_side(door, location)
            context["neighbours"].append({"direction": direction, "room": other_room, "door": door_id,
                                          "state": door["state"], "status": door["status"], "source": door["source"]})
            if other_room is None:
                context["unknown_exits"].append(direction)
        for obj in self.objects.values():
            if obj["location"] == location:
                missing = obj["status"] == "contradicted"
                context["missing_objects" if missing else "objects"].append(self._summary(obj))
                if not missing:
                    for other in self.objects.values():
                        context["relations"] += self._relations_from(obj, other)
        return copy.deepcopy(context)

    def get_map(self):
        # A doorway with one known side must lead somewhere: that room is inferred, not visited.
        inferred = {}
        for door_id, door in self.doors.items():
            if len(door["sides"]) == 1:
                inferred["beyond " + door_id] = {"status": "inferred", "door": door_id,
                                                 "source": door["history"][0]["step"], "glimpses": door["glimpses"]}
        # Return a copy so that callers cannot change our beliefs.
        return copy.deepcopy({"step": self.last_step, "current_room": self.current_room, "rooms": self.rooms,
                              "doors": self.doors, "objects": self.objects, "inferred_rooms": inferred,
                              "changes": self.changes, "ignored": self.ignored})

    def _record_change(self, step, what, id, old, new, evidence_steps):
        self.changes.append({"step": step, "what": what, "id": id, "old": old, "new": new,
                             "evidence_steps": sorted(set(evidence_steps))})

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
            self._record_change(event["step"], "doorway opened" if state == "open" else "doorway locked", door["id"],
                                {"state": door["state"]}, {"state": state}, [door["source"], event["step"]])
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

    # ---------------------------------------------------------- objects
    def _see_objects(self, raw_detections, pose, step, room):
        """One frame, in this order: match, find missing objects, move, create new objects, join late."""
        if not isinstance(raw_detections, list):
            self._ignore(step, room, "detections is not a list")
            return
        usable, weak, unplaced = self._read_detections(raw_detections, pose, step, room)
        detections = self._join_duplicates(usable)

        # 1. Match. An object seen again in its own place cannot be the newer object that was linked to it.
        matches = self._match(detections, room)
        for object_id in matches.values():
            self._clear_doubt(object_id, step)

        # 2. Find missing objects, 3. move the ones that were found elsewhere.
        newly_missing = self._find_missing(detections, matches, weak, unplaced, step, room)
        self._apply_moves(detections, matches, step, room)

        # 4. Create new objects. Any older object not seen in this frame could be the same thing.
        unseen = [obj for obj in self.objects.values() if obj["id"] not in matches.values()]
        for i, d in enumerate(detections):
            if i not in matches:
                matches[i] = self._new_object(d, unseen, room)

        # Relations point to det_ids, so translate them once every detection has an object id.
        object_ids = {det_id: matches[i] for i, d in enumerate(detections) for det_id in d["det_ids"]}
        for i, d in enumerate(detections):
            relations = self._translate_relations(d["relations"], matches[i], object_ids, step, room)
            self._add_sighting(self.objects[matches[i]], d, relations, step)

        # 5. Join a newer object to an older one that turned out to be missing.
        for obj in newly_missing:
            self._join_late(obj, step)

    def _read_detections(self, raw_detections, pose, step, room):
        """-> (usable, weak, unplaced). Everything not usable is recorded as ignored.
        weak: we doubt it, but it has a position, so it can protect a nearby object from being marked missing.
        unplaced: labels of detections without a position, or None where even the label is missing."""
        usable, weak, unplaced = [], [], []
        for d in map(as_dict, raw_detections):
            problem = detection_problem(d)
            if problem:
                self._ignore(step, room, f"detection {d.get('det_id')!r} ({d.get('label')!r}): {problem}")
            if problem and problem.startswith("label"):
                unplaced.append(None)
            elif problem and "confidence" not in problem:
                unplaced.append(d["label"])
            else:
                (weak if problem else usable).append({
                    "det_ids": [d["det_id"]] if isinstance(d.get("det_id"), str) else [],
                    "label": d["label"], "confidence": d.get("confidence"),
                    "xy": to_world_xy(pose, d["bearing_deg"], d["distance_m"]),
                    "partially_visible": d.get("partially_visible") is True,
                    "attributes": dict(as_dict(d.get("attributes"))),
                    "relations": d["relations"] if isinstance(d.get("relations"), list) else []})
        return usable, weak, unplaced

    def _colours_clash(self, a, b):
        """True only if both colours are known and different."""
        a, b = a["attributes"].get("color"), b["attributes"].get("color")
        return self.use_colour and a is not None and b is not None and a != b

    def _join_duplicates(self, detections):
        """Same label, no colour conflict and very close together in one frame: one object, seen twice."""
        # Known colours first, then the most confident, so the order in the frame does not matter.
        detections = sorted(detections, key=lambda d: (self.use_colour and d["attributes"].get("color") is None,
                                                       -d["confidence"]))
        joined = []
        for d in detections:
            twins = [j for j in joined if j["label"] == d["label"] and not self._colours_clash(j, d)
                     and math.dist(j["xy"], d["xy"]) < DUPLICATE_LIMIT_M]
            if not twins:
                joined.append(d)
                continue
            twin = min(twins, key=lambda j: math.dist(j["xy"], d["xy"]))
            twin["det_ids"] = twin["det_ids"] + d["det_ids"]
            twin["relations"] = twin["relations"] + d["relations"]
            twin["attributes"] = {**d["attributes"], **twin["attributes"]}
            twin["confidence"] = max(twin["confidence"], d["confidence"])
            twin["partially_visible"] = twin["partially_visible"] and d["partially_visible"]
        return joined

    def _match(self, detections, room):
        """Greedy matching -> {detection index: object id}."""
        # List every allowed pair of a detection and a known object in this room.
        pairs = []
        for i, d in enumerate(detections):
            for obj in self.objects.values():
                if (obj["location"] != room or not same_kind(d["label"], obj["label"])
                        or self._colours_clash(d, obj["state"])):
                    continue
                distance = math.dist(d["xy"], obj["xy"])
                if distance <= MATCH_LIMIT_M:
                    # False sorts before True, so exact labels come before cup-mug pairs.
                    pairs.append((d["label"] != obj["label"], distance, i, obj["id"]))
        # Accept the closest pair first. Each detection and each object is used at most once.
        matches = {}
        for _, _, i, object_id in sorted(pairs):
            if i not in matches and object_id not in matches.values():
                matches[i] = object_id
        return matches

    def _find_missing(self, detections, matches, weak, unplaced, step, room):
        """Mark objects that should be here but were not detected. -> those that were not missing before."""
        expected = [obj for obj in self.objects.values() if obj["location"] == room]
        if None in unplaced:  # something was seen, but we cannot tell what: it could be any of them
            return []
        if not detections and len(expected) >= 2:
            self._ignore(step, room, "empty frame, but several objects were expected: treated as a camera failure")
            return []
        newly_missing = []
        for obj in expected:
            protected = obj["label"] in unplaced or any(
                w["label"] == obj["label"] and not self._colours_clash(w, obj["state"])
                and math.dist(w["xy"], obj["xy"]) <= MATCH_LIMIT_M for w in weak)
            if obj["id"] in matches.values() or protected:
                continue
            if obj["status"] != "contradicted":
                newly_missing.append(obj)
                self._record_change(step, "object missing", obj["id"], {"location": room, "status": obj["status"]},
                                    {"location": None, "status": "contradicted"}, [obj["last_seen_step"], step])
            obj.update(status="contradicted", source=step, confidence=obj["confidence"] / 2)
            obj["history"].append({"step": step, "event": "missed", "location": room, "confidence": obj["confidence"],
                                   "explanations": ["moved", "hidden", "missed"]})
        return newly_missing

    def _identity(self, label, attributes):
        """What must be equal before we call two things the same object. None: the colour is unknown."""
        if not self.use_colour:
            return (label,)
        colour = attributes.get("color")
        return None if colour is None else (label, colour)

    def _apply_moves(self, detections, matches, step, room):
        """A missing object moved here if it and one unmatched detection can only be each other."""
        missing = [(self._identity(o["label"], o["state"]["attributes"]), o) for o in self.objects.values()
                   if o["status"] == "contradicted"]
        unmatched = [(self._identity(d["label"], d["attributes"]), i) for i, d in enumerate(detections)
                     if i not in matches]
        for identity, i in unmatched:
            candidates = [o for other, o in missing if other == identity]
            rivals = [k for other, k in unmatched if other == identity]
            if identity is None or len(candidates) != 1 or len(rivals) != 1:
                continue
            obj = candidates[0]
            matches[i] = obj["id"]
            old = {"location": obj["location"], "xy": obj["xy"]}
            new = {"location": room, "xy": list(detections[i]["xy"])}
            self._record_change(step, "object moved", obj["id"], old, new, [obj["last_seen_step"], obj["source"], step])
            obj["history"].append({"step": step, "event": "moved", "old": old, "new": new})
            # Restart the average, so that old and new positions are not blended. Old relations no longer hold.
            obj.update(location=room, xy=None, xy_count=0, status="known", relations=[], relations_source=step)

    def _clear_doubt(self, object_id, step):
        """This object is still in its place, so newer objects linked to it are different objects."""
        for newer in self.objects.values():
            if object_id in newer["maybe_same_as"]:
                newer["maybe_same_as"].remove(object_id)
                newer["history"].append({"step": step, "event": "not the same as", "object": object_id})

    def _join_late(self, old, step):
        """The old object is missing. If exactly one newer object may be the same one, they are one object."""
        newer = [o for o in self.objects.values() if old["id"] in o["maybe_same_as"]
                 and o["history"][0]["step"] > old["history"][0]["step"]]
        if old["status"] != "contradicted" or len(newer) != 1 or newer[0]["status"] == "contradicted":
            return
        new = newer[0]
        identity = self._identity(old["label"], old["state"]["attributes"])
        if identity is None or identity != self._identity(new["label"], new["state"]["attributes"]):
            return
        # If the newer object could also be another missing one, joining would be a guess.
        if any(self.objects[i]["status"] == "contradicted" for i in new["maybe_same_as"] if i != old["id"]):
            return

        self._record_change(step, "objects joined", old["id"], {"location": old["location"], "xy": old["xy"]},
                            {"location": new["location"], "xy": new["xy"], "removed_id": new["id"]},
                            [old["last_seen_step"], new["history"][0]["step"], step])
        # Keep the older id and both histories. Everything else comes from the newer object.
        history = sorted(old["history"] + new["history"], key=lambda e: e["step"])
        history.append({"step": step, "event": "joined", "removed_id": new["id"]})
        attributes = {**old["state"]["attributes"], **new["state"]["attributes"]}
        links = [i for i in old["maybe_same_as"] + new["maybe_same_as"] if i != old["id"]]
        old.update({**new, "id": old["id"], "history": history, "maybe_same_as": list(dict.fromkeys(links))})
        old["state"]["attributes"] = attributes
        old["label"] = self._usual_label(old)
        del self.objects[new["id"]]
        # Also redirect ids that were joined into the newer object before.
        self.joined_ids = {i: old["id"] if kept == new["id"] else kept for i, kept in self.joined_ids.items()}
        self.joined_ids[new["id"]] = old["id"]
        # Relations and links that used the removed id now point to the older one.
        for obj in self.objects.values():
            renamed = [(kind, old["id"] if target == new["id"] else target) for kind, target in obj["relations"]]
            obj["relations"] = [r for r in dict.fromkeys(renamed) if r[1] != obj["id"]]
            links = [old["id"] if i == new["id"] else i for i in obj["maybe_same_as"]]
            obj["maybe_same_as"] = [i for i in dict.fromkeys(links) if i != obj["id"]]

    def _usual_label(self, obj):
        """The most common label among the sightings. On a tie, Counter keeps the one seen first."""
        return Counter(e["label"] for e in obj["history"] if e["event"] == "seen").most_common(1)[0][0]

    def _new_object(self, d, unseen, room):
        """Create an object for an unmatched detection. Its first sighting is added afterwards."""
        number = 1
        while f"{d['label']}_{number}" in self.objects or f"{d['label']}_{number}" in self.joined_ids:
            number += 1
        object_id = f"{d['label']}_{number}"
        # It may be an object we already know, seen in a new place. Link them, but do not merge.
        maybe = [o["id"] for o in unseen
                 if same_kind(d["label"], o["label"]) and not self._colours_clash(d, o["state"])]
        self.objects[object_id] = {
            "id": object_id, "label": d["label"], "location": room, "xy": None, "xy_count": 0,
            "state": {"attributes": {}, "partially_visible": False}, "relations": [], "relations_source": None,
            "maybe_same_as": maybe, "status": "known", "history": []}
        return object_id

    def _translate_relations(self, relations, own_id, object_ids, step, room):
        """-> [(type, object id)] instead of the frame's det_ids."""
        translated = []
        for r in map(as_dict, relations):
            target = r.get("target")
            other = object_ids.get(target) if isinstance(target, str) else None
            if other is None or not isinstance(r.get("type"), str):
                self._ignore(step, room, f"relation of {own_id} has no usable target or type: {r!r}")
            elif other != own_id and (r["type"], other) not in translated:
                translated.append((r["type"], other))
        return translated

    def _add_sighting(self, obj, d, relations, step):
        """Update the current belief and keep this sighting, exactly as it was, in the history."""
        n = obj["xy_count"]  # how many sightings are in the average, so a later move can restart it
        old_x, old_y = obj["xy"] or (0.0, 0.0)
        x, y = d["xy"]
        obj["xy"] = [(old_x * n + x) / (n + 1), (old_y * n + y) / (n + 1)]
        obj["xy_count"] = n + 1
        # A half-hidden object shows no colour or relations. That is no evidence against the old ones.
        obj["state"]["attributes"].update(d["attributes"])
        obj["state"]["partially_visible"] = d["partially_visible"]
        if not d["partially_visible"]:
            obj.update(relations=relations, relations_source=step)
        if obj["status"] == "contradicted":
            self._record_change(step, "object found again", obj["id"], {"location": None, "status": "contradicted"},
                                {"location": obj["location"], "status": "known"}, [obj["source"], step])
        obj.update(last_seen_step=step, status="known", source=step, confidence=d["confidence"])
        obj["history"].append({"step": step, "event": "seen", "location": obj["location"], "xy": [x, y],
                               "label": d["label"], "confidence": d["confidence"], "attributes": d["attributes"],
                               "partially_visible": d["partially_visible"], "relations": relations})
        obj["label"] = self._usual_label(obj)

    def _summary(self, obj):
        """The current belief about an object, without its history."""
        return {key: value for key, value in obj.items() if key not in ("history", "relations", "relations_source")}

    def _find_objects(self, name, attributes=None):
        """name is an object id or a label. attributes, such as {"color": "red"}, must all match."""
        name = self.joined_ids.get(name, name)
        if name in self.objects:
            return [self.objects[name]]
        found = [o for o in self.objects.values() if same_kind(o["label"], name)
                 and all(o["state"]["attributes"].get(k) == v for k, v in (attributes or {}).items())]
        # Exact labels win. If there are none, a cup also answers to "mug", because vision confuses them.
        return [o for o in found if o["label"] == name] or found

    # ---------------------------------------------------------- reasoning queries
    def relation_between(self, obj_a, obj_b):
        """obj_a and obj_b are object ids or labels -> one entry per pair of objects they can mean."""
        pairs = {}
        for a in self._find_objects(obj_a):
            for b in self._find_objects(obj_b):
                key = frozenset((a["id"], b["id"]))
                if a is not b and key not in pairs:  # skip an object with itself, and (b, a) after (a, b)
                    relations = self._relations_from(a, b) + self._relations_from(b, a)
                    if not relations:  # neither reports one now, so look for an old one
                        relations = self._old_relations_from(a, b) + self._old_relations_from(b, a)
                    pairs[key] = {"objects": [a["id"], b["id"]], "same_room": a["location"] == b["location"],
                                  "last_seen_steps": [a["last_seen_step"], b["last_seen_step"]],
                                  "relations": relations}
        return {"pairs": list(pairs.values())}

    def _old_relations_from(self, a, b):
        """Relations to b that a reported in the past, with the first later step that spoke against each."""
        found = {}  # relation type -> its latest report
        for event in a["history"]:
            clear = event["event"] == "seen" and not event["partially_visible"]
            # History keeps the ids of that time, so translate ids that were joined into another object.
            reported = [kind for kind, target in event["relations"]
                        if self.joined_ids.get(target, target) == b["id"]] if clear else []
            if clear or event["event"] in ("missed", "moved"):
                for kind, relation in found.items():
                    if kind not in reported:
                        relation.setdefault("contradicted_by", event["step"])  # keep the first one
            for kind in reported:
                found[kind] = {"from": a["id"], "type": kind, "to": b["id"], "source": event["step"],
                               "status": "contradicted"}
        return list(found.values())

    def _relations_from(self, a, b):
        """What a's last clear sighting says about b, and whether a later sighting of b disagrees."""
        found = []
        for kind, target in a["relations"]:
            if target != b["id"]:
                continue
            relation = {"from": a["id"], "type": kind, "to": target, "source": a["relations_source"], "status": "known"}
            # next_to works both ways, so b should report it too. "on" does not: a table never reports the cup.
            newer = b["relations_source"] is not None and b["relations_source"] > a["relations_source"]
            dropped = kind == "next_to" and newer and ("next_to", a["id"]) not in b["relations"]
            missing_steps = [o["source"] for o in (a, b) if o["status"] == "contradicted"]
            if missing_steps or a["location"] != b["location"]:
                relation.update(status="contradicted", contradicted_by=max(missing_steps or [a["source"], b["source"]]))
            elif dropped:
                relation.update(status="contradicted", contradicted_by=b["relations_source"])
            found.append(relation)
        return found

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
        """-> where an object was last observed, when, and with what confidence. None if never seen."""
        found = self._find_objects(label, attributes)
        if not found:
            return None
        obj = max(found, key=lambda o: (o["last_seen_step"], o["confidence"]))
        keys = ("id", "label", "location", "xy", "last_seen_step", "confidence", "status", "source", "maybe_same_as")
        return copy.deepcopy({k: obj[k] for k in keys})

    def promising_unexplored(self):
        """Unexplored places worth a visit, each with a reason (curiosity hook)."""
        routes = self._routes_from(self.current_room)
        places = []
        for door in self.unverified_connections():
            if door["state"] == "blocked":
                continue  # locked doorways are listed under "recheck"
            glimpsed = sorted({label for g in door["glimpses"] for label in g["labels"]})
            reason = f"doorway {door['direction']} of {door['from']} was seen but never walked through"
            if glimpsed:
                reason += "; seen through it: " + ", ".join(glimpsed)
            hops = len(routes[door["from"]]["directions"]) if door["from"] in routes else None
            places.append({"door": door["door"], "from": door["from"], "direction": door["direction"], "hops": hops,
                           "reason": reason, "source": door["source"]})
        places.sort(key=lambda p: (p["hops"] is None, p["hops"] or 0))  # nearest first, no known route last

        locked = [{"door": d["id"], "sides": dict(d["sides"]), "source": d["source"],
                   "reason": f"found locked at step {d['source']}, it may be open again"}
                  for d in self.doors.values() if d["state"] == "blocked"]
        missing = [{"id": o["id"], "location": o["location"], "source": o["source"],
                    "reason": f"last seen in {o['location']} at step {o['last_seen_step']}, "
                              f"not there at step {o['source']}"}
                   for o in self.objects.values() if o["status"] == "contradicted"]
        none_because = None
        if not places:
            untried = len(self.unverified_connections())
            none_because = (f"the only untried doorways ({untried}) are locked" if untried
                            else f"every doorway seen so far ({len(self.doors)}) has been walked through")
        return {"places": places, "none_because": none_because,
                "recheck": {"locked_doorways": locked, "missing_objects": missing}}
