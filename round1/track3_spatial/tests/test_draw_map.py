"""The map pictures.    cd round1/track3_spatial && python -m pytest tests -v"""
from PIL import Image

import test_rooms_doors  # noqa: F401  puts starter/ on the path


def test_both_maps_are_created_and_not_empty(tmp_path):
    import draw_map
    draw_map.main(tmp_path)
    for name in ("map_first_10.png", "map_final.png"):
        assert (tmp_path / name).stat().st_size > 0
        with Image.open(tmp_path / name) as image:
            assert image.width >= 1200
            assert len(image.convert("RGB").getcolors(image.width * image.height)) > 1  # not one blank colour
