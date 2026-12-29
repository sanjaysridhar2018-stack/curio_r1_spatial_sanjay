"""Prints one line per object after replaying the supplied observations, then the red cup's full record.

    cd round1/track3_spatial && python tests/show_objects.py
"""
import json

from test_rooms_doors import replay

wm = replay(22)
print(f"{'ID':<16}{'room':<6}{'last seen':<11}{'sightings':<11}{'status':<14}maybe same as")
for obj in wm.get_map()["objects"].values():
    sightings = sum(event["event"] == "seen" for event in obj["history"])
    print(f"{obj['id']:<16}{obj['location']:<6}{obj['last_seen_step']:<11}{sightings:<11}{obj['status']:<14}"
          f"{', '.join(obj['maybe_same_as'])}".rstrip())

red_cup = wm.get_map()["objects"][wm.last_seen("cup", color="red")["id"]]
print("\nRed cup:")
for key, value in red_cup.items():
    if key != "history":
        print(f"  {key}: {json.dumps(value)}")
print("  history:")
for event in red_cup["history"]:
    print(f"    {json.dumps(event)}")
