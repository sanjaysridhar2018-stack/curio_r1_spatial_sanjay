"""Milestone 3: missing sightings, moves, late joins, the changes list and the last two queries.
    cd round1/track3_spatial && python -m pytest tests -v

Expected answers were worked out by hand from the rules in CLAUDE.md and from observations.jsonl.
"""
import json

import pytest

from test_objects import det, feed, look, seen
from test_rooms_doors import frame, replay
from world_model import WorldModel


def bed(det_id="bed"):
    """Something else to see, so that the frame is not empty."""
    return det(det_id, "bed", 0, 3)


def red(x, y=0, det_id="cup", **more):
    return det(det_id, "cup", x, y, "red", **more)


def events(wm, object_id):
    return [(e["step"], e["event"]) for e in wm.objects[object_id]["history"]]


def cups(wm):
    return [i for i, o in wm.objects.items() if o["label"] == "cup"]


# ---------------------------------------------------------------- the nine tests Sanjay asked for
def test_cup_missing_then_found_in_another_room():
    wm = feed(look(0, red(1), bed()), look(1, bed()), look(2, red(2), room="B"))
    assert cups(wm) == ["cup_1"]
    cup = wm.objects["cup_1"]
    assert (cup["location"], cup["status"], cup["last_seen_step"]) == ("B", "known", 2)
    assert events(wm, "cup_1") == [(0, "seen"), (1, "missed"), (2, "moved"), (2, "seen")]
    assert cup["history"][0]["location"] == "A" and cup["history"][0]["xy"] == pytest.approx([1, 0])


def test_cup_found_before_its_old_room_is_rechecked_is_joined_later():
    note = det("note", "note", 2, 0.5, relations=[("next_to", "cup")])
    wm = feed(look(0, red(1), bed()), look(1, red(2), note, room="B"), look(2, red(2.2), note, room="B"))
    assert wm.objects["cup_2"]["maybe_same_as"] == ["cup_1"]  # seeing the newer cup twice settles nothing
    wm.update_world_model(look(3, bed()))
    assert cups(wm) == ["cup_1"]
    cup = wm.objects["cup_1"]
    assert (cup["location"], cup["status"], cup["last_seen_step"], cup["maybe_same_as"]) == ("B", "known", 2, [])
    assert cup["xy"] == pytest.approx([2.1, 0]) and cup["xy_count"] == 2
    assert events(wm, "cup_1") == [(0, "seen"), (1, "seen"), (2, "seen"), (3, "missed"), (3, "joined")]
    assert wm.objects["note_1"]["relations"] == [("next_to", "cup_1")]
    assert wm.last_seen("cup_2")["id"] == "cup_1"  # the removed ID still finds the object


def test_two_identical_cups_both_confirmed():
    wm = feed(look(0, red(1), bed()), look(1, red(2), room="B"))
    assert wm.objects["cup_2"]["maybe_same_as"] == ["cup_1"]
    wm.update_world_model(look(2, red(1), bed()))
    assert cups(wm) == ["cup_1", "cup_2"]
    assert wm.objects["cup_1"]["maybe_same_as"] == wm.objects["cup_2"]["maybe_same_as"] == []
    wm.update_world_model(look(3, bed()))  # cup_1 goes missing later: cup_2 is still another cup
    assert cups(wm) == ["cup_1", "cup_2"] and wm.objects["cup_1"]["status"] == "contradicted"


def test_red_cup_missing_blue_cup_appears():
    wm = feed(look(0, red(1), bed()), look(1, det("d0", "cup", 1, 0, "blue"), bed()))
    assert cups(wm) == ["cup_1", "cup_2"]
    assert wm.objects["cup_1"]["status"] == "contradicted" and wm.objects["cup_1"]["location"] == "A"
    assert wm.objects["cup_2"]["status"] == "known" and wm.objects["cup_2"]["maybe_same_as"] == []


def test_two_missing_red_cups_one_appears_is_not_guessed():
    wm = feed(look(0, red(1, det_id="a"), red(4, det_id="b"), bed()), look(1, bed()), look(2, red(1), room="B"))
    assert cups(wm) == ["cup_1", "cup_2", "cup_3"]
    assert wm.objects["cup_3"]["maybe_same_as"] == ["cup_1", "cup_2"]
    wm.update_world_model(look(3, bed()))  # missing again is still no reason to choose
    assert cups(wm) == ["cup_1", "cup_2", "cup_3"]


def test_cup_moves_three_metres_within_a_room():
    wm = feed(look(0, red(1), bed()), look(1, red(1), bed()), look(2, red(4), bed()))
    cup = wm.objects["cup_1"]
    assert cups(wm) == ["cup_1"] and cup["xy"] == pytest.approx([4, 0]) and cup["xy_count"] == 1
    assert events(wm, "cup_1") == [(0, "seen"), (1, "seen"), (2, "missed"), (2, "moved"), (2, "seen")]


def test_missed_twice_then_seen():
    wm = feed(look(0, red(1, confidence=0.8), bed()), look(1, bed()))
    assert (wm.objects["cup_1"]["status"], wm.objects["cup_1"]["confidence"]) == ("contradicted", 0.4)
    wm.update_world_model(look(2, bed()))
    cup = wm.objects["cup_1"]
    assert (cup["confidence"], cup["source"], cup["last_seen_step"]) == (0.2, 2, 0)
    assert cup["history"][-1]["explanations"] == ["moved", "hidden", "missed"]
    wm.update_world_model(look(3, red(1, confidence=0.9), bed()))
    assert (cup["status"], cup["confidence"], cup["source"]) == ("known", 0.9, 3)
    assert events(wm, "cup_1") == [(0, "seen"), (1, "missed"), (2, "missed"), (3, "seen")]


def no_detections_field():
    f = look(1)
    del f["detections"]
    return f


@pytest.mark.parametrize("second", [
    look(1, det("d0", "lamp", 1, 1), room="B"), no_detections_field(),
    {**look(1, bed()), "pose": {"x": None, "y": 0, "heading": "E"}}, look(1)],
    ids=["other room", "no detections field", "invalid pose", "empty furnished room"])
def test_nothing_goes_missing(second):
    wm = feed(look(0, red(1), bed()), second)
    assert all(o["status"] == "known" for o in wm.objects.values())
    assert wm.objects["cup_1"]["confidence"] == 0.9 and wm.get_map()["changes"] == []


def test_label_is_the_most_common_one_and_the_id_stays():
    wm = feed(look(0, det("d0", "mug", 1, 0, "red")), look(1, red(1)))
    assert wm.objects["mug_1"]["label"] == "mug"  # one each: keep the first
    wm = feed(look(0, det("d0", "mug", 1, 0, "red")), *[look(s, red(1)) for s in (1, 2, 3)])
    assert list(wm.objects) == ["mug_1"] and wm.objects["mug_1"]["label"] == "cup"


# ---------------------------------------------------------------- missing sightings: more rules
def test_a_single_expected_object_goes_missing_in_an_empty_frame():
    wm = feed(look(0, red(1)), look(1))
    assert wm.objects["cup_1"]["status"] == "contradicted"
    assert "camera failure" in feed(look(0, red(1), bed()), look(1)).ignored[0]["reason"]


def test_empty_frame_counts_objects_already_missing():
    wm = feed(look(0, red(1), bed()), look(1, bed()), look(2))  # two expected: the bed and the missing cup
    assert (wm.objects["bed_1"]["status"], wm.objects["cup_1"]["confidence"]) == ("known", 0.45)  # not halved again
    assert "camera failure" in wm.ignored[0]["reason"]


@pytest.mark.parametrize("weak, status", [
    (det("w", "cup", 1.5, 0, confidence=0.3), "known"), (det("w", "cup", 2.5, 0, confidence=0.3), "contradicted"),
    (det("w", "cup", 1, 0, "blue", confidence=0.3), "contradicted"), (det("w", "bowl", 1, 0, confidence=0.3), "contradicted")],
    ids=["near", "too far", "other colour", "other label"])
def test_low_confidence_detection_protects_only_its_own_object(weak, status):
    wm = feed(look(0, red(1), bed()), look(1, weak, bed()))
    assert wm.objects["cup_1"]["status"] == status
    assert wm.objects["cup_1"]["last_seen_step"] == 0 and len(cups(wm)) == 1  # protected, but not a sighting


def test_unplaced_detection_protects_its_label_and_missing_label_protects_all():
    no_bearing, no_label = red(1), red(1)
    no_bearing["bearing_deg"], no_label["label"] = None, None
    start = look(0, red(1), det("d1", "lamp", 2, 2), bed())
    wm = feed(start, look(1, no_bearing, bed()))
    assert (wm.objects["cup_1"]["status"], wm.objects["lamp_1"]["status"]) == ("known", "contradicted")
    wm = feed(start, look(1, no_label, bed()))
    assert all(o["status"] == "known" for o in wm.objects.values())


# ---------------------------------------------------------------- moves and joins: more rules
def test_two_new_red_cups_are_not_a_move():
    wm = feed(look(0, red(1), bed()), look(1, bed()), look(2, red(1, det_id="a"), red(4, det_id="b"), room="B"))
    assert cups(wm) == ["cup_1", "cup_2", "cup_3"] and wm.objects["cup_1"]["status"] == "contradicted"
    assert wm.objects["cup_2"]["maybe_same_as"] == wm.objects["cup_3"]["maybe_same_as"] == ["cup_1"]


@pytest.mark.parametrize("first, second", [
    (det("d0", "cup", 1, 0), det("d0", "cup", 4, 0)), (red(1), det("d0", "cup", 4, 0)),
    (red(1), det("d0", "cup", 4, 0, confidence=0.4, hidden=True)), (det("d0", "cup", 1, 0), red(4))])
def test_unknown_colour_never_confirms_a_move(first, second):
    wm = feed(look(0, first, bed()), look(1, second, bed()))
    assert cups(wm) == ["cup_1", "cup_2"] and wm.objects["cup_2"]["maybe_same_as"] == ["cup_1"]


def test_unknown_colour_never_confirms_a_late_join():
    wm = feed(look(0, red(1), bed()), look(1, det("d0", "cup", 1, 0), room="B"), look(2, bed()))
    assert cups(wm) == ["cup_1", "cup_2"]


def test_no_late_join_when_two_missing_cups_fit():
    wm = feed(look(0, red(1, det_id="a"), red(4, det_id="b"), bed()), look(1, red(1), room="B"), look(2, bed()))
    assert cups(wm) == ["cup_1", "cup_2", "cup_3"]
    assert wm.objects["cup_3"]["maybe_same_as"] == ["cup_1", "cup_2"]


def test_no_late_join_when_the_newer_cup_is_missing_too():
    lamp = det("lamp", "lamp", 2, 2)
    wm = feed(look(0, red(1), bed()), look(1, red(1), lamp, room="B"), look(2, lamp, room="B"), look(3, bed()))
    assert cups(wm) == ["cup_1", "cup_2"]


def test_two_late_joins_in_a_row():
    wm = feed(look(0, red(1), bed()), look(1, red(1), det("l", "lamp", 2, 2), room="B"), look(2, red(1), room="C"),
              look(3, det("l", "lamp", 2, 2), room="B"), look(4, bed()))
    assert cups(wm) == ["cup_1"] and wm.objects["cup_1"]["location"] == "C"
    assert wm.last_seen("cup_2")["id"] == wm.last_seen("cup_3")["id"] == "cup_1"


def test_removed_id_is_never_used_again():
    wm = feed(look(0, red(1), bed()), look(1, red(2), room="B"), look(2, bed()), look(3, det("d0", "cup", 1, 0, "blue"), bed()))
    assert cups(wm) == ["cup_1", "cup_3"]


def test_use_colour_false_drops_the_colour_condition():
    wm = feed(look(0, red(1), bed()), look(1, det("d0", "cup", 4, 0, "blue"), bed()), use_colour=False)
    assert cups(wm) == ["cup_1"]  # wrong in the real world: this is what the ablation measures


# ---------------------------------------------------------------- supplied data
def test_supplied_red_cup_is_one_cup():
    cup = replay(22).objects["cup_1"]
    assert (cup["location"], cup["last_seen_step"], cup["status"], seen_count(cup)) == ("R3", 19, "known", 3)
    assert [(e["step"], e["event"]) for e in cup["history"]] == [
        (6, "seen"), (7, "seen"), (15, "missed"), (19, "moved"), (19, "seen")]


def seen_count(obj):
    return sum(e["event"] == "seen" for e in obj["history"])


def test_supplied_changes():
    changes = replay(22).get_map()["changes"]
    assert [(c["step"], c["what"], c["id"], c["evidence_steps"]) for c in changes] == [
        (15, "object missing", "cup_1", [7, 15]), (17, "doorway locked", "R4:W", [16, 17]),
        (19, "object moved", "cup_1", [7, 15, 19])]
    assert (changes[2]["old"]["location"], changes[2]["new"]["location"]) == ("R4", "R3")
    assert (changes[1]["old"]["state"], changes[1]["new"]["state"]) == ("open", "blocked")


def test_a_doorway_that_opens_is_a_change():
    wm = feed(frame(0, "A", ["N"]), frame(1, "A", ["N"], "N", "failed", "door_locked"), frame(2, "B", ["S"], "N"))
    assert [(c["what"], c["evidence_steps"]) for c in wm.changes] == [("doorway opened", [1, 2])]


def test_spatial_context():
    context = replay(15).get_spatial_context("R4")
    assert [(n["direction"], n["room"], n["state"]) for n in context["neighbours"]] == [("S", "R2", "open"), ("W", "R5", "open")]
    assert {o["id"] for o in context["objects"]} == {"chair_1", "saucer_1", "dining_table_1"}
    assert [(o["id"], o["last_seen_step"], o["source"]) for o in context["missing_objects"]] == [("cup_1", 7, 15)]
    assert [(r["from"], r["type"], r["to"], r["status"]) for r in context["relations"]] == [
        ("saucer_1", "on", "dining_table_1", "known")]
    assert context["unknown_exits"] == []
    assert replay(9).get_spatial_context("R1")["unknown_exits"] == ["N", "W"]
    unknown = replay(9).get_spatial_context("R3")
    assert unknown["status"] == "unknown" and unknown["objects"] == unknown["neighbours"] == []


def test_relations_of_a_moved_cup():
    wm = replay(22)
    pair, = wm.relation_between("cup", "kettle")["pairs"]
    assert [(r["type"], r["source"], r["status"]) for r in pair["relations"]] == [("next_to", 19, "known")]
    old = wm.relation_between("cup", "saucer")["pairs"][0]["relations"]  # from history, neither reports it now
    assert [(r["from"], r["type"], r["to"], r["source"], r["status"], r["contradicted_by"]) for r in old] == [
        ("cup_1", "next_to", "saucer_1", 7, "contradicted", 15), ("saucer_1", "next_to", "cup_1", 7, "contradicted", 15)]
    missing, = replay(15).relation_between("cup", "dining_table")["pairs"]
    assert [(r["type"], r["status"], r["contradicted_by"]) for r in missing["relations"]] == [("on", "contradicted", 15)]


def test_old_relation_is_found_after_a_join_removed_the_id():
    note = det("note", "note", 2, 0.5)
    wm = feed(look(0, red(1), bed()), look(1, red(2), {**note, "relations": [{"type": "next_to", "target": "cup"}]}, room="B"),
              look(2, bed()), look(3, red(2), note, room="B"))
    assert cups(wm) == ["cup_1"]  # the note's history still says cup_2
    relation, = wm.relation_between("note", "cup")["pairs"][0]["relations"]
    assert (relation["to"], relation["source"], relation["status"], relation["contradicted_by"]) == ("cup_1", 1, "contradicted", 3)


def test_promising_places_have_reasons():
    answer = replay(9).promising_unexplored()  # the robot is in R5
    assert [(p["from"], p["direction"], p["hops"]) for p in answer["places"]] == [
        ("R5", "S", 0), ("R1", "N", 3), ("R1", "W", 3)]  # nearest first, by the only known route R5-R4-R2-R1
    kitchen = next(p for p in answer["places"] if p["direction"] == "W")
    assert "counter, fridge" in kitchen["reason"]
    assert answer["none_because"] is None and answer["recheck"] == {"locked_doorways": [], "missing_objects": []}


def test_nothing_unexplored_but_things_to_recheck():
    answer = replay(17).promising_unexplored()
    assert answer["places"] == [] and "6" in answer["none_because"]
    assert [d["door"] for d in answer["recheck"]["locked_doorways"]] == ["R4:W"]
    assert [o["id"] for o in answer["recheck"]["missing_objects"]] == ["cup_1"]
    assert replay(22).promising_unexplored()["recheck"]["missing_objects"] == []


def test_untried_but_locked_doorway_is_not_called_promising():
    wm = feed(frame(0, "A", ["N"]), frame(1, "A", ["N"], "N", "failed", "door_locked"))
    answer = wm.promising_unexplored()
    assert answer["places"] == [] and "locked" in answer["none_because"]
    assert [d["door"] for d in answer["recheck"]["locked_doorways"]] == ["A:N"]


# ---------------------------------------------------------------- simulator events, our own small house
def test_simulator_event_moves_the_cup(tmp_path):
    from curio_env import CurioEnv, FakeVision
    layout = {"id": "test_event", "start": "A",
              "locations": {"A": {"pos": [0, 0], "room": "hall"}, "B": {"pos": [0, 1], "room": "hall"},
                            "C": {"pos": [0, 2], "room": "hall"}},
              "edges": [{"a": "A", "b": "B", "dir_from_a": "N"}, {"a": "B", "b": "C", "dir_from_a": "N"}],
              "objects": [{"id": "x1", "category": "cup", "location": "B", "pos": [1, 1], "color": "red"},
                          {"id": "x2", "category": "bed", "location": "B", "pos": [-1, 1], "large": True},
                          {"id": "x3", "category": "lamp", "location": "A", "pos": [-1, 1]}],
              "events": [{"on_leave": "B", "move_object": "x1", "to": "A", "pos": [1, 0]}]}
    path = tmp_path / "event.json"
    path.write_text(json.dumps(layout))
    env = CurioEnv(path, run_dir=tmp_path / "run")
    vision, wm = FakeVision(env), WorldModel()
    o = env.reset()
    for direction in ["N", "N", "S", "S", None]:
        wm.update_world_model({**o, "detections": vision.detect(o["image"])})
        if direction:
            o = env.step({"action": "MOVE_TO_ADJACENT_LOCATION", "direction": direction})
    env.close()
    assert cups(wm) == ["cup_1"] and wm.objects["cup_1"]["location"] == "A"
    assert [(c["step"], c["what"]) for c in wm.changes] == [(3, "object missing"), (4, "object moved")]
