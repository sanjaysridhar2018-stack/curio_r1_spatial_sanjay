"""Milestone 1: rooms and doorways.    cd round1/track3_spatial && python -m pytest tests -v

Expected answers were worked out by hand from observations.jsonl, not copied from the model's output.
"""
import json
import sys
from pathlib import Path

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
