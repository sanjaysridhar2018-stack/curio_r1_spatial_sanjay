"""Draws what WorldModel believes. It uses only get_map(), never the hidden layout.

    cd round1/track3_spatial && python starter/draw_map.py
"""
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from world_model import WorldModel

TRACK = Path(__file__).resolve().parent.parent

# Sizes in pixels
PX_PER_M = 170
BOX_W = 460
LINE_H = 44     # height of one line of text in a room
HEADER_H = 74   # space for the room name
MARGIN = 350    # space around the rooms, enough for an untried doorway and its labels
TITLE_H = 130
LEGEND_H = 300
STUB = 90       # length of an untried doorway
LOCKED_STUB = 160  # length of a locked doorway that was never crossed, with room for its text

BLACK, GREY, GREEN, RED = (20, 20, 20), (120, 120, 120), (0, 130, 60), (200, 30, 30)
WHITE, HIGHLIGHT = (255, 255, 255), (255, 243, 200)
STEP = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}  # on the picture, y grows downwards


def font(size):
    return ImageFont.load_default(size)  # comes with Pillow, so it looks the same on every computer


# ---------------------------------------------------------------- line styles
def open_line(draw, a, b):
    """Solid green."""
    draw.line([a, b], fill=GREEN, width=12)


def locked_line(draw, a, b):
    """Two thin red lines with an X in the middle."""
    length = math.dist(a, b)
    dx, dy = -(b[1] - a[1]) / length * 7, (b[0] - a[0]) / length * 7  # 7 px to each side of the line
    for sign in (1, -1):
        draw.line([(a[0] + sign * dx, a[1] + sign * dy), (b[0] + sign * dx, b[1] + sign * dy)], fill=RED, width=4)
    x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    draw.line([(x - 24, y - 24), (x + 24, y + 24)], fill=RED, width=10)
    draw.line([(x - 24, y + 24), (x + 24, y - 24)], fill=RED, width=10)


def untried_line(draw, start, direction):
    """Short grey dashes ending in "?". -> the position of the "?"."""
    dx, dy = STEP[direction]
    for i in range(0, STUB, 30):
        draw.line([(start[0] + dx * i, start[1] + dy * i), (start[0] + dx * (i + 18), start[1] + dy * (i + 18))],
                  fill=GREY, width=8)
    end = start[0] + dx * (STUB + 22), start[1] + dy * (STUB + 22)
    draw.text(end, "?", fill=BLACK, font=font(48), anchor="mm")
    return end


# ---------------------------------------------------------------- text
def object_lines(obj):
    """-> [(text, colour)] for one object: its name, then a note if it is missing or has moved."""
    colour = obj["state"]["attributes"].get("color")
    name = obj["id"] + (f" ({colour})" if colour else "")
    if obj["status"] == "contradicted":
        since = next(e["step"] for e in obj["history"] if e["event"] == "missed" and e["step"] > obj["last_seen_step"])
        return [(name, GREY), (f"    missing since step {since}", GREY)]
    # The last other room it was seen in. This also covers an object that was joined late.
    earlier = [e["location"] for e in obj["history"] if e["event"] == "seen" and e["location"] != obj["location"]]
    return [(name, BLACK)] + ([(f"    moved from {earlier[-1]}", BLACK)] if earlier else [])


def door_labels(door):
    return sorted({label for glimpse in door["glimpses"] for label in glimpse["labels"]})


# ---------------------------------------------------------------- the map
def draw_map(world_map, path):
    # A room without any valid pose has no position, so it cannot be drawn. It is named under the title.
    rooms = {room_id: r for room_id, r in world_map["rooms"].items() if r["xy"]}
    unplaced = [room_id for room_id in world_map["rooms"] if room_id not in rooms]
    lines = {room_id: [line for obj in world_map["objects"].values() if obj["location"] == room_id
                       for line in object_lines(obj)] for room_id in rooms}
    box_h = HEADER_H + LINE_H * max([len(text) for text in lines.values()] + [1]) + 14

    # Turn metres into pixels. North is +y in the house but up, so -y, on the picture.
    xs, ys = [r["xy"][0] for r in rooms.values()] or [0], [r["xy"][1] for r in rooms.values()] or [0]
    centre = {room_id: (MARGIN + BOX_W / 2 + (r["xy"][0] - min(xs)) * PX_PER_M,
                        TITLE_H + MARGIN * 0.6 + box_h / 2 + (max(ys) - r["xy"][1]) * PX_PER_M)
              for room_id, r in rooms.items()}
    width = max(1900, int(2 * MARGIN + BOX_W + (max(xs) - min(xs)) * PX_PER_M))
    map_bottom = int(TITLE_H + MARGIN * 1.2 + box_h + (max(ys) - min(ys)) * PX_PER_M)
    image = Image.new("RGB", (width, map_bottom + LEGEND_H), WHITE)
    draw = ImageDraw.Draw(image)

    def side(room_id, direction):
        """The middle of one side of a room box, where its doorway is drawn."""
        x, y = centre[room_id]
        return x + STEP[direction][0] * BOX_W / 2, y + STEP[direction][1] * box_h / 2

    for door in world_map["doors"].values():
        ends = [(room_id, d) for room_id, d in door["sides"].items() if room_id in rooms]
        if len(ends) < len(door["sides"]):
            continue  # it touches a room that could not be drawn
        if len(ends) == 2:
            a, b = side(*ends[0]), side(*ends[1])
            if door["state"] == "open":
                open_line(draw, a, b)
        else:  # only one side is known, so draw a short stub and no room
            a, direction = side(*ends[0]), ends[0][1]
            dx, dy = STEP[direction]
            b = a[0] + dx * LOCKED_STUB, a[1] + dy * LOCKED_STUB
            if door["state"] == "unknown":
                x, y = untried_line(draw, a, direction)
                labels = "\n".join(door_labels(door))
                anchor = "rm" if direction == "W" else "lm"
                draw.multiline_text((x + (-26 if direction == "W" else 26), y), labels, fill=BLACK, font=font(30),
                                    anchor=anchor, align="right" if direction == "W" else "left")
        if door["state"] == "blocked":
            locked_line(draw, a, b)
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            if abs(a[0] - b[0]) > abs(a[1] - b[1]):  # a line across: text above and below it
                draw.text((x, y - 48), "locked", fill=RED, font=font(30), anchor="mm")
                draw.text((x, y + 48), f"step {door['source']}", fill=RED, font=font(30), anchor="mm")
            else:                                    # a line up or down: text beside it
                draw.text((x + 40, y), f"locked, step {door['source']}", fill=RED, font=font(30), anchor="lm")

    for room_id, (x, y) in centre.items():
        here = room_id == world_map["current_room"]
        left, top = x - BOX_W / 2, y - box_h / 2
        draw.rectangle([left, top, left + BOX_W, top + box_h], fill=HIGHLIGHT if here else WHITE, outline=BLACK,
                       width=12 if here else 4)
        draw.text((left + 26, top + 40), room_id, fill=BLACK, font=font(46), anchor="lm")
        if here:
            draw.text((left + BOX_W - 26, top + 40), "robot is here", fill=BLACK, font=font(30), anchor="rm")
        for i, (text, colour) in enumerate(lines[room_id]):
            draw.text((left + 26, top + HEADER_H + LINE_H * (i + 0.5)), text, fill=colour, font=font(32), anchor="lm")

    title = f"What the robot believes after step {world_map['step']}"
    draw.text((60, 70), title, fill=BLACK, font=font(56), anchor="lm")
    if unplaced:
        note = "No valid position, not drawn: " + ", ".join(unplaced)
        draw.text((60, 125), note, fill=BLACK, font=font(30), anchor="lm")
    # North arrow
    draw.line([(width - 90, 130), (width - 90, 60)], fill=BLACK, width=8)
    draw.polygon([(width - 90, 34), (width - 112, 72), (width - 68, 72)], fill=BLACK)
    draw.text((width - 135, 84), "N", fill=BLACK, font=font(46), anchor="rm")
    draw_legend(draw, map_bottom, width)
    image.save(path)


def draw_legend(draw, top, width):
    draw.line([(60, top), (width - 60, top)], fill=GREY, width=3)
    draw.text((60, top + 45), "Legend", fill=BLACK, font=font(40), anchor="lm")
    left, middle = 60, width // 2 + 60
    rows = [top + 110, top + 175, top + 240]

    def explain(x, y, text):
        draw.text((x + 180, y), text, fill=BLACK, font=font(30), anchor="lm")

    open_line(draw, (left, rows[0]), (left + 150, rows[0]))
    explain(left, rows[0], "Open doorway: the robot walked through it")
    locked_line(draw, (left, rows[1]), (left + 150, rows[1]))
    explain(left, rows[1], "Locked doorway, and the step it was found locked")
    untried_line(draw, (left, rows[2]), "E")
    explain(left, rows[2], "Untried doorway, with what was glimpsed through it")

    draw.rectangle([middle, rows[0] - 22, middle + 150, rows[0] + 22], fill=HIGHLIGHT, outline=BLACK, width=12)
    explain(middle, rows[0], "Thick border: the room the robot is in")
    draw.rectangle([middle, rows[1] - 22, middle + 150, rows[1] + 22], outline=BLACK, width=4)
    explain(middle, rows[1], "Thin border: another visited room")
    draw.text((middle, rows[2]), "cup_1 (red)", fill=GREY, font=font(28), anchor="lm")
    explain(middle, rows[2], "Grey name: missing from where it was last seen")


def main(out_dir=TRACK / "outputs"):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    observations = [json.loads(line) for line in (TRACK / "observations.jsonl").read_text().splitlines()]
    model = WorldModel()
    for number, observation in enumerate(observations, start=1):
        model.update_world_model(observation)
        if number == 10:
            draw_map(model.get_map(), out_dir / "map_first_10.png")
    draw_map(model.get_map(), out_dir / "map_final.png")


if __name__ == "__main__":
    main()
