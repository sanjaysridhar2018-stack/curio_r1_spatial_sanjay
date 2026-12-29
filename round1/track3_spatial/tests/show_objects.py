"""Prints one line per object after replaying the supplied observations.

    cd round1/track3_spatial && python tests/show_objects.py
"""
from test_rooms_doors import replay

print(f"{'ID':<16}{'room':<6}{'last seen':<11}{'sightings':<11}maybe same as")
for obj in replay(22).get_map()["objects"].values():
    sightings = sum(event["event"] == "seen" for event in obj["history"])
    print(f"{obj['id']:<16}{obj['location']:<6}{obj['last_seen_step']:<11}{sightings:<11}{', '.join(obj['maybe_same_as'])}".rstrip())
