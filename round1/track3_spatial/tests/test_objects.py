"""Milestone 2: objects (missing sightings and moves come later).
    cd round1/track3_spatial && python -m pytest tests -v

Expected answers were worked out by hand from observations.jsonl, not copied from the model's output.
"""
import json
import math

import pytest

from test_rooms_doors import OBS, frame, replay  # also puts starter/ and curio_env on the path
from world_model import WorldModel


def det(det_id, label, x, y, color=None, relations=(), confidence=0.9, hidden=False):
    """A detection of something at house position (x, y), for a robot at (0, 0) facing east."""
    return {"det_id": det_id, "label": label, "confidence": confidence, "partially_visible": hidden,
            "bearing_deg": math.degrees(math.atan2(y, x)), "distance_m": math.hypot(x, y),
            "attributes": {"color": color} if color else {},
            "relations": [{"type": t, "target": target} for t, target in relations]}


def look(step, *detections, room="A"):
    """The robot stands in a room and sees these detections."""
    f = frame(step, room, ["N"], action="EXPLORE")
    f["pose"] = {"x": 0.0, "y": 0.0, "heading": "E"}
    f["detections"] = list(detections)
    return f


def feed(*frames, **options):
    wm = WorldModel(**options)
    for f in frames:
        wm.update_world_model(f)
    return wm


def seen(wm, object_id):
    """Total number of sightings, from the history."""
    return sum(e["event"] == "seen" for e in wm.objects[object_id]["history"])


# ---------------------------------------------------------------- supplied data
def test_supplied_objects_rooms_steps_and_sightings():
    wm = replay(22)
    assert {i: (o["location"], o["last_seen_step"], seen(wm, i)) for i, o in wm.objects.items()} == {
        "mat_1": ("R0", 1, 2), "plant_1": ("R1", 20, 6),
        "coffee_table_1": ("R2", 21, 3), "remote_1": ("R2", 21, 3), "sofa_1": ("R2", 21, 3),
        "chair_1": ("R4", 22, 4), "cup_1": ("R3", 19, 3), "saucer_1": ("R4", 22, 4), "dining_table_1": ("R4", 22, 4),
        "bed_1": ("R5", 17, 5), "lamp_1": ("R5", 17, 5),
        "counter_1": ("R3", 19, 3), "fridge_1": ("R3", 19, 3), "kettle_1": ("R3", 19, 3)}


def test_the_two_red_cup_sightings_are_one_cup():
    objects = replay(22).get_map()["objects"]
    assert [i for i, o in objects.items() if o["label"] == "cup"] == ["cup_1"]
    assert all(o["maybe_same_as"] == [] for o in objects.values())


def test_position_is_the_average_in_the_house_frame():
    mat = replay(1).objects["mat_1"]  # 0.6 m straight ahead, facing north, at steps 0 and 1
    assert mat["xy"] == pytest.approx([(0.01 - 0.17) / 2, (0.19 + 0.6 - 0.13 + 0.6) / 2])
    assert mat["xy_count"] == 2


def test_relations_use_object_ids_and_old_ones_stay_in_history():
    assert set(replay(7).objects["saucer_1"]["relations"]) == {("on", "dining_table_1"), ("next_to", "cup_1")}
    saucer = replay(15).objects["saucer_1"]  # d1 is now the saucer, d2 the table, and the cup is gone
    assert saucer["relations"] == [("on", "dining_table_1")]
    assert ("next_to", "cup_1") in saucer["history"][1]["relations"]


def test_relation_between_cup_and_saucer():
    pair, = replay(9).relation_between("cup", "saucer")["pairs"]
    assert pair["objects"] == ["cup_1", "saucer_1"] and pair["same_room"] is True
    assert [(r["from"], r["type"], r["to"], r["source"], r["status"]) for r in pair["relations"]] == [
        ("cup_1", "next_to", "saucer_1", 7, "known"), ("saucer_1", "next_to", "cup_1", 7, "known")]


def test_relation_is_contradicted_when_a_later_sighting_drops_it():
    relation, = replay(15).relation_between("cup_1", "saucer_1")["pairs"][0]["relations"]
    assert (relation["from"], relation["source"]) == ("cup_1", 7)
    assert (relation["status"], relation["contradicted_by"]) == ("contradicted", 15)


def test_relation_between_unrelated_or_unknown_objects():
    wm = replay(22)
    assert wm.relation_between("bed", "sofa")["pairs"][0]["relations"] == []
    assert wm.relation_between("bed", "sofa")["pairs"][0]["same_room"] is False
    assert wm.relation_between("cup", "piano")["pairs"] == []
    assert wm.relation_between("cup", "cup")["pairs"] == []  # there is one cup, never paired with itself
    two = feed(look(0, det("d0", "cup", 1, 0, "red"), det("d1", "cup", 2, 0, "blue")))
    pair, = two.relation_between("cup", "cup")["pairs"]  # each pair once
    assert set(pair["objects"]) == {"cup_1", "cup_2"}


def test_last_seen():
    before, after = replay(9).last_seen("cup", color="red"), replay(22).last_seen("cup", color="red")
    assert (before["id"], before["location"], before["last_seen_step"], before["confidence"]) == ("cup_1", "R4", 7, 0.96)
    assert (after["id"], after["location"], after["last_seen_step"], after["confidence"]) == ("cup_1", "R3", 19, 0.97)
    assert after["maybe_same_as"] == []
    assert replay(22).last_seen("cup", color="blue") is None
    assert replay(22).last_seen("piano") is None


# ---------------------------------------------------------------- bad detections
@pytest.mark.parametrize("field, value, reason", [
    ("label", None, "label"), ("label", "", "label"), ("label", 5, "label"),
    ("bearing_deg", None, "bearing_deg"), ("bearing_deg", float("nan"), "bearing_deg"), ("bearing_deg", "left", "bearing_deg"),
    ("distance_m", None, "distance_m"), ("distance_m", float("inf"), "distance_m"), ("distance_m", -1.0, "distance_m"),
    ("confidence", None, "confidence"), ("confidence", 1.5, "confidence"), ("confidence", 0.49, "low confidence")])
def test_bad_detections_are_ignored_and_recorded(field, value, reason):
    bad = det("d0", "cup", 1, 0)
    bad[field] = value
    wm = feed(look(0, bad, det("d1", "bed", 2, 0)))
    assert list(wm.objects) == ["bed_1"]
    assert len(wm.ignored) == 1 and "d0" in wm.ignored[0]["reason"] and reason in wm.ignored[0]["reason"]


def test_missing_fields_and_wrong_types_do_not_crash():
    odd = {"det_id": ["x"], "label": "vase", "confidence": 0.9, "bearing_deg": 0, "distance_m": 1,
           "attributes": None, "relations": [None, {"type": "on", "target": ["d1"]}, {"type": "on", "target": "d9"}]}
    wm = feed(look(0, None, {}, odd))
    assert list(wm.objects) == ["vase_1"] and wm.objects["vase_1"]["relations"] == []
    assert len(wm.ignored) == 5  # two empty detections and three relations without a usable target
    f = look(1)
    f["detections"] = "cup"
    wm.update_world_model(f)
    assert len(wm.ignored) == 6 and "detections" in wm.ignored[-1]["reason"]


def test_confidence_limit_and_half_hidden_objects():
    wm = feed(look(0, det("d0", "cup", 1, 0, confidence=0.5), det("d1", "bed", 2, 0, confidence=0.35, hidden=True),
                   det("d2", "bowl", 0, 2, confidence=0.45)))
    assert list(wm.objects) == ["cup_1", "bed_1"]
    assert wm.objects["bed_1"]["state"]["partially_visible"] is True


def test_bad_pose_leaves_objects_alone_but_keeps_doorways():
    f = look(1, det("d0", "cup", 1, 0), det("d1", "bed", 2, 0))
    f["pose"] = {"x": None, "y": 0, "heading": "E"}
    f["exits"] = ["N", "S"]
    wm = feed(look(0, det("d0", "cup", 1, 0)), f)
    assert list(wm.objects) == ["cup_1"] and wm.objects["cup_1"]["last_seen_step"] == 0
    assert list(wm.rooms["A"]["exits"]) == ["N", "S"]


def test_no_detections_field_changes_no_object():
    start = look(0, det("d0", "cup", 1, 0))
    nothing = look(1)
    del nothing["detections"]
    wm = feed(start, nothing)
    assert wm.get_map()["objects"] == feed(start).get_map()["objects"] and wm.ignored == []


def test_empty_list_with_one_expected_object_marks_it_missing():
    wm = feed(look(0, det("d0", "cup", 1, 0)), look(1))
    cup = wm.objects["cup_1"]
    assert (cup["status"], cup["source"], cup["last_seen_step"], cup["confidence"]) == ("contradicted", 1, 0, 0.45)
    assert list(wm.objects) == ["cup_1"] and wm.ignored == []


# ---------------------------------------------------------------- duplicates in one frame
def test_duplicates_become_one_object_and_both_det_ids_point_to_it():
    wm = feed(look(0, det("d0", "cup", 1, 0, confidence=0.7), det("d1", "cup", 1.2, 0, "red", confidence=0.9),
                   det("d2", "saucer", 1, 0.5, relations=[("next_to", "d0")]),
                   det("d3", "spoon", 1, -0.5, relations=[("next_to", "d1")])))
    assert set(wm.objects) == {"cup_1", "saucer_1", "spoon_1"} and seen(wm, "cup_1") == 1
    assert wm.objects["saucer_1"]["relations"] == wm.objects["spoon_1"]["relations"] == [("next_to", "cup_1")]
    assert wm.objects["cup_1"]["state"]["attributes"] == {"color": "red"}


@pytest.mark.parametrize("second", [
    det("d1", "cup", 1.4, 0, "red"),    # too far apart
    det("d1", "cup", 1.1, 0, "blue"),   # colour conflict
    det("d1", "saucer", 1.1, 0, "red")])  # other label
def test_these_are_not_duplicates(second):
    wm = feed(look(0, det("d0", "cup", 1, 0, "red"), second))
    assert len(wm.objects) == 2
    assert all(o["maybe_same_as"] == [] for o in wm.objects.values())  # seen together, so certainly different


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 0, 2), (1, 2, 0)])
def test_uncoloured_duplicate_joins_the_nearest_colour_in_any_order(order):
    detections = [det("red", "cup", 1.0, 0, "red"), det("plain", "cup", 1.1, 0), det("blue", "cup", 1.25, 0, "blue"),]
    note = det("n", "note", 3, 0, relations=[("next_to", "plain")])
    wm = feed(look(0, *[detections[i] for i in order], note))
    cups = {o["state"]["attributes"]["color"]: i for i, o in wm.objects.items() if o["label"] == "cup"}
    assert len(cups) == 2 and wm.objects["note_1"]["relations"] == [("next_to", cups["red"])]


# ---------------------------------------------------------------- matching
def test_greedy_matching_takes_the_closest_pair_first():
    # chair_1 at x=1.0, chair_2 at x=1.8. Next frame: chairs at 1.5 and 2.0.
    # Closest pair is 2.0 -> chair_2 (0.2 m), so 1.5 must go to chair_1 (0.5 m), although chair_2 is nearer to it.
    wm = feed(look(0, det("d0", "chair", 1.0, 0), det("d1", "chair", 1.8, 0)))
    ids = {round(o["xy"][0], 1): i for i, o in wm.objects.items()}
    wm.update_world_model(look(1, det("d0", "chair", 1.5, 0), det("d1", "chair", 2.0, 0)))
    assert len(wm.objects) == 2
    assert wm.objects[ids[1.0]]["xy"][0] == pytest.approx(1.25) and wm.objects[ids[1.8]]["xy"][0] == pytest.approx(1.9)


def test_each_object_is_used_once_per_frame():
    wm = feed(look(0, det("d0", "chair", 1, 0)), look(1, det("d0", "chair", 1.1, 0), det("d1", "chair", 1.6, 0)))
    assert set(wm.objects) == {"chair_1", "chair_2"}
    assert wm.objects["chair_1"]["xy"][0] == pytest.approx(1.05)
    assert wm.objects["chair_2"]["maybe_same_as"] == []  # chair_1 was seen in the same frame


def test_match_limit_is_one_metre():
    assert len(feed(look(0, det("d0", "cup", 1, 0)), look(1, det("d0", "cup", 1.95, 0))).objects) == 1
    wm = feed(look(0, det("d0", "cup", 1, 0)), look(1, det("d0", "cup", 2.05, 0)))
    assert wm.objects["cup_2"]["maybe_same_as"] == ["cup_1"]


def test_only_objects_in_the_current_room_match():
    wm = feed(look(0, det("d0", "cup", 1, 0, "red")), look(1, det("d0", "cup", 1, 0, "red"), room="B"))
    assert wm.objects["cup_1"]["location"] == "A" and wm.objects["cup_2"]["location"] == "B"
    assert wm.objects["cup_2"]["maybe_same_as"] == ["cup_1"]


def test_different_known_colours_never_match():
    wm = feed(look(0, det("d0", "cup", 1, 0, "red")), look(1, det("d0", "cup", 1, 0, "blue")))
    assert set(wm.objects) == {"cup_1", "cup_2"}
    assert wm.objects["cup_2"]["maybe_same_as"] == []  # a different colour is clear evidence


def test_use_colour_false_ignores_colour():
    one = feed(look(0, det("d0", "cup", 1, 0, "red")), look(1, det("d0", "cup", 1, 0, "blue")), use_colour=False)
    assert list(one.objects) == ["cup_1"]
    joined = feed(look(0, det("d0", "cup", 1, 0, "red"), det("d1", "cup", 1.1, 0, "blue")), use_colour=False)
    assert list(joined.objects) == ["cup_1"]


def test_half_hidden_object_matches_and_keeps_what_was_known():
    wm = feed(look(0, det("d0", "cup", 1, 0, "red", [("on", "d1")]), det("d1", "table", 1, 0.5)),
              look(1, det("d0", "cup", 1.2, 0, confidence=0.4, hidden=True), det("d1", "table", 1, 0.5)))
    cup = wm.objects["cup_1"]
    assert set(wm.objects) == {"cup_1", "table_1"}
    assert cup["state"] == {"attributes": {"color": "red"}, "partially_visible": True}
    assert cup["relations"] == [("on", "table_1")] and cup["relations_source"] == 0  # hidden is not evidence against it
    assert (cup["last_seen_step"], cup["confidence"]) == (1, 0.4)


def test_colour_is_learned_when_a_hidden_object_is_revealed():
    wm = feed(look(0, det("d0", "cup", 1, 0, confidence=0.4, hidden=True)), look(1, det("d0", "cup", 1, 0, "red")))
    assert list(wm.objects) == ["cup_1"] and wm.last_seen("cup", color="red")["id"] == "cup_1"


def test_cup_and_mug_match_but_an_exact_label_is_preferred():
    wm = feed(look(0, det("d0", "cup", 1, 0, "red")), look(1, det("d0", "mug", 1.1, 0, "red")))
    assert list(wm.objects) == ["cup_1"] and wm.objects["cup_1"]["history"][1]["label"] == "mug"
    assert wm.last_seen("mug")["id"] == "cup_1"
    # The mug is nearer to cup_1, but the cup has the exact label.
    wm = feed(look(0, det("d0", "cup", 1, 0)), look(1, det("d0", "mug", 1.1, 0), det("d1", "cup", 1.5, 0)))
    assert wm.objects["cup_1"]["xy"][0] == pytest.approx(1.25) and "mug_1" in wm.objects


# ---------------------------------------------------------------- simulator, noisy vision, our own small house
@pytest.mark.parametrize("seed", range(20))
def test_noisy_simulator_makes_no_false_objects(seed, tmp_path):
    from curio_env import CurioEnv, FakeVision
    layout = {"id": "test_kitchen", "start": "A", "locations": {"A": {"pos": [0, 0], "room": "hall"}}, "edges": [],
              "objects": [
                  {"id": "x1", "category": "cup", "location": "A", "pos": [1, 1], "color": "red", "on": "x3"},
                  {"id": "x2", "category": "cup", "location": "A", "pos": [-1, -1], "color": "blue", "occluded": True},
                  {"id": "x3", "category": "dining_table", "location": "A", "pos": [1, 1.2], "large": True}]}
    path = tmp_path / "kitchen.json"
    path.write_text(json.dumps(layout))
    env = CurioEnv(path, run_dir=tmp_path / "run", seed=seed, odometry_noise=0.1)
    vision, wm = FakeVision(env, noise="noisy", seed=seed), WorldModel()
    o = env.reset()
    for action in [{"action": "EXPLORE"}] * 5 + [{"action": "INSPECT", "target": "d1"}] + [{"action": "EXPLORE"}] * 5:
        wm.update_world_model({**o, "detections": vision.detect(o["image"])})
        o = env.step(action)
    env.close()
    assert len(wm.objects) == 3
    assert wm.last_seen("cup", color="red")["last_seen_step"] == wm.last_seen("cup", color="blue")["last_seen_step"] == 10
