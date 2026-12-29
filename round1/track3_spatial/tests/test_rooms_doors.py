"""Milestone 1: rooms and doorways.    cd round1/track3_spatial && python -m pytest tests -v

Expected answers were worked out by hand from observations.jsonl, not copied from the model's output.
"""
import json
import sys
from pathlib import Path

import pytest

TRACK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TRACK / "starter"))
sys.path.insert(0, str(TRACK.parent.parent))  # for curio_env
from world_model import WorldModel  # noqa: E402

OBS = [json.loads(line) for line in (TRACK / "observations.jsonl").read_text().splitlines()]


def replay(last_step):
    wm = WorldModel()
    for o in OBS[:last_step + 1]:
        wm.update_world_model(o)
    return wm


def frame(step, room, exits, direction=None, status="success", reason=None, action="MOVE_TO_ADJACENT_LOCATION"):
    """A small hand-made observation in the supplied format."""
    last_action = {"action": action, "direction": direction} if step else None
    return {"t": step, "location_id": room, "pose": {"x": 0, "y": 0, "heading": "N"}, "exits": exits,
            "last_action": last_action, "last_outcome": {"status": status, "reason": reason} if step else None}


def feed(*frames):
    wm = WorldModel()
    for f in frames:
        wm.update_world_model(f)
    return wm


def door(wm, room, direction):
    return wm.doors[wm.rooms[room]["exits"][direction]]


# ---------------------------------------------------------------- supplied data
def test_final_map_has_six_rooms_and_six_doorways():
    wm = replay(22)
    assert set(wm.rooms) == {"R0", "R1", "R2", "R3", "R4", "R5"}
    assert sorted(sorted(d["sides"].items()) for d in wm.doors.values()) == [
        [("R0", "N"), ("R1", "S")], [("R1", "E"), ("R2", "W")], [("R1", "N"), ("R5", "S")],
        [("R1", "W"), ("R3", "E")], [("R2", "N"), ("R4", "S")], [("R4", "W"), ("R5", "E")]]
    assert wm.get_map()["inferred_rooms"] == {}
    assert wm.unverified_connections() == []


def test_unverified_doorways_shrink_as_they_are_crossed():
    def sides(step):
        return {(u["from"], u["direction"]) for u in replay(step).unverified_connections()}
    assert sides(9) == {("R1", "N"), ("R1", "W"), ("R5", "S")}
    assert sides(10) == {("R1", "W")}  # R1 north and R5 south turned out to be one doorway
    assert sides(11) == set()


def test_room_behind_a_doorway_is_inferred_until_visited():
    before, after = replay(10).get_map(), replay(11).get_map()
    assert "R3" not in before["rooms"] and "R3" in after["rooms"]
    assert before["inferred_rooms"]["beyond R1:W"]["glimpses"][0]["labels"] == ["counter", "fridge"]
    assert after["inferred_rooms"] == {}


def test_locked_door_changes_belief_but_keeps_history():
    assert door(replay(16), "R4", "W")["state"] == "open"
    d = door(replay(22), "R4", "W")
    assert (d["state"], d["status"], d["source"]) == ("blocked", "known", 17)
    assert d["history"][-1]["overturned"] == {"state": "open", "source": 16, "status": "contradicted"}
    assert [e["step"] for e in d["history"] if e["event"] == "crossed"] == [8, 15, 16]


def test_routes_avoid_the_locked_door():
    assert replay(16).shortest_known_route("R5", "R4")["rooms"] == ["R5", "R4"]
    wm = replay(22)
    assert wm.shortest_known_route("R5", "R4") == {"rooms": ["R5", "R1", "R2", "R4"], "directions": ["S", "E", "N"]}
    assert wm.shortest_known_route("R0", "R4")["rooms"] == ["R0", "R1", "R2", "R4"]
    assert wm.shortest_known_route("R0", "R9") is None
    assert wm.reachable_rooms("R0") == ["R1", "R2", "R3", "R4", "R5"]


def test_connection_between():
    wm = replay(9)
    assert wm.connection_between("R2", "R4")["door"]["sides"] == {"R2": "N", "R4": "S"}
    assert wm.connection_between("R1", "R5")["connected"] is None   # not crossed yet
    assert wm.connection_between("R0", "R4")["connected"] is False  # R0's only exit leads to R1


# ---------------------------------------------------------------- rules in CLAUDE.md
def test_blocked_doorway_can_open_again():
    wm = feed(frame(0, "A", ["N"]), frame(1, "A", ["N"], "N", "failed", "door_locked"))
    assert door(wm, "A", "N")["state"] == "blocked"
    wm.update_world_model(frame(2, "B", ["S"], "N"))
    assert door(wm, "A", "N")["state"] == "open"


def test_other_failures_are_recorded_but_do_not_block():
    wm = feed(frame(0, "A", ["N"]), frame(1, "A", ["N"], "N", "failed", "slipped"),
              frame(2, "A", ["N"], "E", "failed", "no_doorway"))
    assert door(wm, "A", "N")["state"] == "unknown"
    assert door(wm, "A", "N")["history"][-1]["reason"] == "slipped"
    assert wm.rooms["A"]["history"][-1]["reason"] == "no_doorway"
    assert list(wm.rooms["A"]["exits"]) == ["N"]


def test_skipped_step_does_not_link_rooms():
    wm = feed(frame(0, "A", ["N"]), frame(2, "C", ["S"], "N"))
    assert wm.connection_between("A", "C")["connected"] is None
    assert wm.reachable_rooms("A") == []


def test_merge_keeps_evidence_and_state_of_both_doorways():
    # Loop A-B-C-D. A's west door is found locked, then the robot arrives through it from D.
    wm = feed(frame(0, "A", ["N", "W"]), frame(1, "A", ["N", "W"], "W", "failed", "door_locked"),
              frame(2, "B", ["S", "W"], "N"), frame(3, "D", ["E", "S"], "W"), frame(4, "C", ["N", "E"], "S"),
              frame(5, "A", ["N", "W"], "E"))
    d = door(wm, "A", "W")
    assert d is door(wm, "C", "E") and d["state"] == "open"
    merged = next(e for e in d["history"] if e["event"] == "merged")
    assert merged["before"] == {"A:W": {"state": "blocked", "source": 1}, "C:E": {"state": "unknown", "source": 4}}
    assert any(e.get("reason") == "door_locked" for e in d["history"])
    assert d["history"][-1]["overturned"]["state"] == "blocked"


def test_get_map_returns_a_copy():
    wm = replay(4)
    wm.get_map()["rooms"].clear()
    assert len(wm.rooms) == 3


# ---------------------------------------------------------------- fixes after milestone 1
def test_old_and_duplicate_observations_are_ignored():
    wm = replay(17)
    before = wm.get_map()
    wm.update_world_model(OBS[17])  # duplicate: the locked door again
    wm.update_world_model(OBS[4])   # old: the robot was in R2 then
    after = wm.get_map()
    assert after["current_room"] == "R5" and after["step"] == 17
    assert after["rooms"] == before["rooms"] and after["doors"] == before["doors"]
    assert [(i["step"], i["location"], i["last_step"]) for i in after["ignored"]] == [(17, "R5", 17), (4, "R2", 17)]
    wm.update_world_model(OBS[18])  # the next real step still works
    assert wm.current_room == "R1" and door(wm, "R5", "S")["source"] == 18


def test_room_position_is_the_average_pose():
    rooms = replay(22).get_map()["rooms"]
    # R0 was seen at steps 0 and 1, R3 at steps 11, 12 and 19.
    assert rooms["R0"]["xy"] == pytest.approx([(0.01 - 0.17) / 2, (0.19 - 0.13) / 2])
    assert rooms["R3"]["xy"] == pytest.approx([(-4.11 - 4.14 - 4.03) / 3, (4.09 + 3.69 + 3.87) / 3])
    assert rooms["R3"]["pose_count"] == 3


def test_connection_says_whether_the_door_is_passable():
    def answer(step, a, b):
        c = replay(step).connection_between(a, b)
        return c["connected"], c["passable"]
    assert answer(16, "R4", "R5") == (True, True)
    assert answer(17, "R4", "R5") == (True, False)   # still a doorway, but locked
    assert answer(9, "R1", "R5") == (None, None)     # not crossed yet
    assert answer(9, "R0", "R4") == (False, False)   # no direct doorway


# ---------------------------------------------------------------- bad input rules in CLAUDE.md
MISSING = object()


def damaged(observation, field, value):
    """A copy of an observation with one field removed or replaced."""
    o = dict(observation)
    if value is MISSING:
        del o[field]
    else:
        o[field] = value
    return o


@pytest.mark.parametrize("field, value", [
    ("t", MISSING), ("t", None), ("t", "3"), ("t", 3.5), ("t", True), ("t", -1),
    ("location_id", MISSING), ("location_id", None), ("location_id", ""), ("location_id", 7)])
def test_bad_step_or_location_ignores_the_whole_frame(field, value):
    wm = replay(2)
    before = wm.get_map()
    wm.update_world_model(damaged(OBS[3], field, value))
    after = wm.get_map()
    assert len(after["ignored"]) == 1
    assert after["ignored"][0]["reason"] == {"t": "step", "location_id": "location_id"}[field] + " is missing or invalid"
    assert {k: v for k, v in after.items() if k != "ignored"} == {k: v for k, v in before.items() if k != "ignored"}


def test_ignored_frame_leaves_a_gap_so_the_next_move_is_not_linked():
    wm = replay(3)
    wm.update_world_model(damaged(OBS[4], "location_id", MISSING))  # the robot moved to R2 here
    wm.update_world_model(OBS[5])
    wm.update_world_model(OBS[6])
    assert wm.connection_between("R1", "R2")["connected"] is None
    assert wm.connection_between("R2", "R4")["connected"] is True


@pytest.mark.parametrize("pose", [
    MISSING, None, "north", {"x": 0.1, "heading": "N"}, {"x": None, "y": 4.0, "heading": "N"},
    {"x": float("nan"), "y": 4.0, "heading": "N"}, {"x": float("inf"), "y": 4.0, "heading": "N"},
    {"x": True, "y": 4.0, "heading": "N"}, {"x": 0.1, "y": 4.0}, {"x": 0.1, "y": 4.0, "heading": "up"}])
def test_bad_pose_keeps_room_and_doorways_but_not_position(pose):
    wm = replay(1)
    wm.update_world_model(damaged(OBS[2], "pose", pose))
    assert wm.current_room == "R1" and wm.connection_between("R0", "R1")["passable"] is True
    assert wm.rooms["R1"]["xy"] is None and wm.rooms["R1"]["pose_count"] == 0  # unknown, not (0, 0)
    assert [(i["step"], "pose" in i["reason"]) for i in wm.get_map()["ignored"]] == [(2, True)]
    wm.update_world_model(OBS[3])  # the next good pose is used on its own
    assert wm.rooms["R1"]["xy"] == pytest.approx([0.05, 4.49])


def test_exits_other_than_nesw_are_recorded_and_ignored():
    bad = ["UP", "n", "", None, 5, ["N"], {"doorway": True}, {"direction": "NE", "doorway": True}]
    wm = feed(frame(0, "A", ["N", {"direction": "E", "doorway": True}] + bad))
    assert list(wm.rooms["A"]["exits"]) == ["N", "E"] and len(wm.doors) == 2
    assert len(wm.ignored) == len(bad) and all("exit" in i["reason"] for i in wm.ignored)


@pytest.mark.parametrize("exits", [MISSING, None, "N", 5])
def test_exits_that_are_not_a_list_are_recorded(exits):
    wm = feed(damaged(frame(0, "A", []), "exits", exits))
    assert wm.current_room == "A" and wm.doors == {}
    assert len(wm.ignored) == 1 and "exit" in wm.ignored[0]["reason"]


@pytest.mark.parametrize("exits", [MISSING, [], ["S", None]])
def test_unreadable_exits_do_not_prove_there_is_no_doorway(exits):
    first = [frame(0, "A", ["N"]), damaged(frame(1, "B", ["S"], "N"), "exits", exits)]
    expected = False if exits == [] else None  # an empty list is readable: B has no other exits
    assert feed(*first).connection_between("B", "C")["connected"] is expected
    wm = feed(*first, frame(2, "B", ["S"], action="EXPLORE"))  # a later frame lists every exit
    assert wm.connection_between("B", "C")["connected"] is False


@pytest.mark.parametrize("status", ["success", "failed"])
@pytest.mark.parametrize("direction", ["UP", None, ["N"]])
def test_moves_in_a_bad_direction_create_no_doorway(status, direction):
    wm = feed(frame(0, "A", ["N"]), frame(1, "B" if status == "success" else "A", ["S"], direction, status, "door_locked"))
    assert all(d in ("N", "S") for r in wm.rooms.values() for d in r["exits"])
    assert all(d["state"] == "unknown" for d in wm.doors.values())
    assert len(wm.ignored) == 1 and "direction" in wm.ignored[0]["reason"]


def test_glimpses_through_a_bad_exit_are_recorded_and_ignored():
    look = frame(1, "A", ["N"], action="EXPLORE")
    look["last_outcome"]["glimpses"] = {"N": ["bed"], "UP": ["sofa"]}
    wm = feed(frame(0, "A", ["N"]), look)
    assert list(wm.rooms["A"]["exits"]) == ["N"] and door(wm, "A", "N")["glimpses"][0]["labels"] == ["bed"]
    assert len(wm.ignored) == 1 and "exit" in wm.ignored[0]["reason"]


# ---------------------------------------------------------------- two doorways between the same rooms
def test_two_doorways_one_open_one_locked_is_passable():
    a, b = ["N", "E"], ["S", "W"]
    wm = feed(frame(0, "A", a), frame(1, "B", b, "N"), frame(2, "A", a, "S"),
              frame(3, "A", a, "N", "failed", "door_locked"), frame(4, "B", b, "E"))
    assert door(wm, "A", "N")["state"] == "blocked" and door(wm, "A", "E")["state"] == "open"
    for rooms in (("A", "B"), ("B", "A")):
        answer = wm.connection_between(*rooms)
        assert answer["connected"] is True and answer["passable"] is True
        assert answer["door"]["id"] == "A:E"  # the one the robot can use
    assert wm.shortest_known_route("A", "B")["directions"] == ["E"]
    wm.update_world_model(frame(5, "B", b, "W", "failed", "door_locked"))  # now both are locked
    assert wm.connection_between("A", "B")["passable"] is False


# ---------------------------------------------------------------- simulator format, with our own small house
def test_simulator_format_and_return(tmp_path):
    from curio_env import CurioEnv
    layout = {"id": "test_corridor", "start": "A", "objects": [],
              "locations": {"A": {"pos": [0, 0], "room": "hall"}, "B": {"pos": [0, 1], "room": "hall"},
                            "C": {"pos": [0, 2], "room": "hall"}},
              "edges": [{"a": "A", "b": "B", "dir_from_a": "N"}, {"a": "B", "b": "C", "dir_from_a": "N"}]}
    path = tmp_path / "corridor.json"
    path.write_text(json.dumps(layout))
    env = CurioEnv(path, run_dir=tmp_path / "run")
    wm = WorldModel()
    wm.update_world_model(env.reset())
    for action in ({"action": "MOVE_TO_ADJACENT_LOCATION", "direction": "N"},
                   {"action": "MOVE_TO_ADJACENT_LOCATION", "direction": "N"}, {"action": "RETURN"},
                   {"action": "MOVE_TO_ADJACENT_LOCATION", "direction": "N"}):
        wm.update_world_model(env.step(action))
    env.close()
    assert wm.current_room == "B"
    assert sorted(sorted(d["sides"]) for d in wm.doors.values()) == [["A", "B"], ["B", "C"]]  # no A-C edge
    assert wm.shortest_known_route("A", "C")["directions"] == ["N", "N"]
