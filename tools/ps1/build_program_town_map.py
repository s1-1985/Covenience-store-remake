"""Builds vertical_slice.json's "guide_town_map" block from the PS program's own
beginner town (DAT/TOWN0001.BIN, CONFIRMED_BINARY), replacing the reading of
the guide's start screenshot (task #90). See docs/decisions/0209-*.md.

TOWN0001.BIN: a 17-byte header, then the 60x50 town, 8 bytes a square:
+0 tile number (u16), +2..+5 the program's square figures (+4 class, +5 flags),
+6 the square's customer mix (i16, -1 = none; ps1_program_tables.customer_mixes).
A building of the program's building-type table (0x8009DA10: name, width,
height, first/last tile) covers its squares with its tiles in row order, so a
square carrying a type's first tile is a building's top-left square.
"""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "game" / "data" / "vertical_slice.json"
EXE = ROOT / "assets" / "raw" / "ps1_disc_analysis_v1" / "files" / "SLPS_007.82"
TOWN = ROOT / "assets" / "raw" / "ps1_disc_analysis_v1" / "files" / "DAT" / "TOWN0001.BIN"

sys.path.insert(0, str(ROOT / "reference_sim"))
sys.path.insert(0, str(ROOT / "tools"))
from conveni_sim.baseline_data import TOWN_BUILDINGS  # noqa: E402
from guide_store_site import (  # noqa: E402
    RIVAL_ACTIONS, RIVAL_AI, RIVAL_STORES, TOWN_GROWTH, inducement_block, store_site_rules,
)

WIDTH, HEIGHT = 60, 50
# The program's building types (0x8009DA10 index) as the guide's DATA4
# buildings (reference_sim TOWN_BUILDINGS ids); same names and sizes.
PROGRAM_TYPES = {
    5: "police_box_building", 6: "fire_station_building", 7: "station_small", 8: "station_large",
    9: "village_office", 10: "prefectural_office", 11: "metropolitan_government_office",
    12: "kindergarten_building", 13: "elementary_school_building", 14: "middle_school_building",
    15: "high_school_building", 16: "university_building", 17: "vocational_school_building",
    18: "amusement_park_building", 19: "aquarium_building", 20: "zoo_building", 21: "small_park_building",
    22: "large_park_building", 23: "game_center", 24: "pachinko_parlor", 25: "company_small_a",
    26: "company_small_b", 27: "company_small_c", 28: "company_large_a", 29: "company_large_b",
    30: "house_small_a", 31: "house_small_b", 32: "house_small_c", 33: "house_small_d",
    34: "house_medium_a", 35: "house_medium_b", 36: "house_large_c", 37: "bathhouse", 38: "gym_building",
    39: "athletic_field_building", 40: "pool_building", 41: "event_hall_building",
    42: "family_restaurant", 43: "family_restaurant_a", 44: "family_restaurant_b", 45: "restaurant",
    46: "fast_food_a", 47: "fast_food_b", 48: "ramen_shop", 49: "soba_shop", 50: "izakaya_a",
    51: "izakaya_b", 52: "izakaya_c", 53: "bookstore", 54: "toy_store", 55: "clothing_store",
    56: "electronics_store",
}
# REMAKE_BALANCED_DEFAULT: the buildings this project has no picture of are
# drawn with the nearest picture it has.
ART = {
    "pachinko_parlor": "game_center", "company_large_b": "company_large_a", "house_small_d": "house_small_b",
    "bathhouse": "house_medium_b", "family_restaurant": "fast_food_a", "family_restaurant_a": "fast_food_a",
    "family_restaurant_b": "fast_food_b", "restaurant": "fast_food_b", "small_park_building": "large_park_building",
    "station_large": "station_small",
}
# Ground: REMAKE_BALANCED_DEFAULT -- the program's five ground tiles 40-44
# (44 is the type table's 空き地) are strewn over the town about evenly, so
# they read as variants of one ground (inference). The guide's screenshot
# (the earlier 41x35 map) shows that ground as about 68% grass, 23% trees and
# 9% bare; one of five (41) is drawn as trees, the rest as grass.
GROUND = {40: "G", 41: "g", 42: "G", 43: "G", 44: "G"}
ROAD_TILES = (50, 51, 52)
RAIL_TILE = 53
TOWN_HALL_LOT_TILE = 520
RIVAL_STORE_TILES = range(12, 20)
TERRAIN_TILES = {
    "G": "map_grass_plain",
    "g": "map_trees_sparse",
    "L": "map_concrete",
    "B": "map_grass_plain",
    "T": "map_rail_ew",
    "R": "map_road_ew",
}


def _types(exe):
    def at(ram, size):
        start = ram - 0x80010000 + 0x800
        return exe[start:start + size]

    types = {}
    for index in range(69):
        raw = at(0x8009DA10 + 56 * index, 56)
        width, height = struct.unpack("<2i", raw[24:32])
        first, last = struct.unpack("<2i", raw[32:40])
        types[index] = {"name": raw[:24].split(b"\0")[0].decode("shift_jis"), "size": (width, height), "tiles": (first, last)}
    return types


def read_town():
    exe = EXE.read_bytes()
    town = TOWN.read_bytes()
    squares = town[17:17 + 8 * WIDTH * HEIGHT]
    types = _types(exe)

    def tile(x, y):
        return struct.unpack("<H", squares[8 * (y * WIDTH + x):8 * (y * WIDTH + x) + 2])[0]

    def mix(x, y):
        return struct.unpack("<h", squares[8 * (y * WIDTH + x) + 6:8 * (y * WIDTH + x) + 8])[0]

    first_tiles = {t["tiles"][0]: index for index, t in types.items() if index in PROGRAM_TYPES}
    rows = [[""] * WIDTH for _ in range(HEIGHT)]
    buildings = []
    for y in range(HEIGHT):
        for x in range(WIDTH):
            value = tile(x, y)
            if value in GROUND:
                rows[y][x] = GROUND[value]
            elif value in ROAD_TILES:
                rows[y][x] = "R"
            elif value == RAIL_TILE:
                rows[y][x] = "T"
            elif value == TOWN_HALL_LOT_TILE:
                rows[y][x] = "L"
            elif value in RIVAL_STORE_TILES:
                rows[y][x] = "G"
            if value in first_tiles:
                index = first_tiles[value]
                width, height = types[index]["size"]
                building_id = PROGRAM_TYPES[index]
                entry = {
                    "tile": [x, y], "size": [width, height], "sprite": building_id, "program_type": index,
                    "mixes": [mix(x + dx, y + dy) for dy in range(height) for dx in range(width)],
                }
                if building_id in ART:
                    entry["art"] = ART[building_id]
                buildings.append(entry)
                for dy in range(height):
                    for dx in range(width):
                        rows[y + dy][x + dx] = "B"
    assert all(all(c for c in row) for row in rows), "every square is read"
    rival_sites = []
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if tile(x, y) in RIVAL_STORE_TILES and tile(x, y) % 4 == 0:
                rival_sites.append((x, y))
    return ["".join(row) for row in rows], buildings, rival_sites


def build():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    rows, buildings, _sites = read_town()
    starts = config["ps1_program_tables"]["rival_company"]["start_stores"]
    rivals = [
        dict(rival, position=list(start["program_site"]), permits_held=[], buyable="buyout_yen" in rival["guide_data"])
        for rival, start in zip(RIVAL_STORES, starts)
    ]
    inducement = inducement_block()
    wanted = {b["sprite"] for b in buildings} | {f["sprite"] for f in inducement["facilities"]}
    wanted |= {m["sprite"] for m in TOWN_GROWTH["milestones"]}
    catalog = {}
    for profile in TOWN_BUILDINGS:
        if profile.id in wanted:
            catalog[profile.id] = {
                "name": profile.display_name_ja,
                "price": profile.building_price_yen.value,
                "wanted": list(profile.wanted_products.value),
                "overnight": profile.active_overnight.value,
            }
    lot = [(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == "L"]
    growth = dict(TOWN_GROWTH)
    growth["town_hall_lot"] = [min(x for x, _ in lot), min(y for _, y in lot)] if lot else None
    return {
        "evidence_note": (
            "Task #139. The beginner town (初級マップ) as the PS program carries it: DAT/TOWN0001.BIN's "
            "60x50 squares (CONFIRMED_BINARY, tools/ps1/build_program_town_map.py) -- every road, the railway, "
            "the 役場用地 and each building with the program's type (0x8009DA10) and each of its squares' "
            "customer mix; the rival 本店 and 2号店 on the program's own sites. It replaces the reading of the "
            "guide p.11 screenshot (task #90), which showed part of the town with a different road grid. "
            "Task #93: the town is drawn with the generated terrain tiles and building sprites of "
            "assets/raw/conveni_map_assets_v2 (new art, not original graphics); the player's store as the 本店 "
            "mark (CONFIRMED_VISUAL, map_blue_hq), the rivals as the red 本/02 marks (CONFIRMED_VISUAL, gameplay "
            "video). building_catalog: each building's DATA4 name, printed price, 主なほしい品物 and whether it has "
            "customers late at night (CONFIRMED_OFFICIAL, guide p.92-95). Task #98: rival_stores -- the beginner "
            "map starts with the rival's 本店 and 2号店 (CONFIRMED_OFFICIAL, the beginner map's DATA block; "
            "guide_data copies its figures). REMAKE_BALANCED_DEFAULT: which terrain tile stands for each of the "
            "program's ground tiles (41 trees; 40, 42, 43 and the 空き地 44 grass -- the five are strewn about evenly, "
            "read as variants of one ground, and the guide screenshot's ground is mostly grass, about a quarter "
            "trees) and, "
            "for the buildings this project has no picture of (art), which picture stands in."
        ),
        "source_file": "assets/raw/ps1_disc_analysis_v1/files/DAT/TOWN0001.BIN",
        "legend": {
            "G": "grass", "g": "trees", "L": "town_hall_lot",
            "R": "road", "T": "railway", "B": "building",
        },
        "terrain_tiles": TERRAIN_TILES,
        "buildings": buildings,
        "building_catalog": catalog,
        "store_site": store_site_rules(rows, buildings),
        "rival_stores": rivals,
        "rival_actions": RIVAL_ACTIONS,
        "rival_ai": RIVAL_AI,
        "inducement": inducement,
        "town_growth": growth,
        "store_mark_sprite": "map_blue_hq",
        "width_tiles": WIDTH,
        "height_tiles": HEIGHT,
        "tile_rows": rows,
    }


def main():
    text = CONFIG.read_text(encoding="utf-8")
    block = build()
    start = text.find('\n  "guide_town_map": ')
    assert start != -1
    following = re.search(r'\n  "[^"]+": ', text[start + 1:])
    tail = "\n}\n" if following is None else text[start + 1 + following.start():]
    head = text[:start].rstrip().rstrip(",") if following is None else text[:start]
    body = json.dumps(block, ensure_ascii=False, indent=2)
    body = re.sub(r"\[\s*(-?[\d.]+),\s*(-?[\d.]+)\s*\]", r"[\1, \2]", body)
    body = "\n".join("  " + line for line in body.splitlines()).lstrip()
    if following is None:
        text = head + ',\n  "guide_town_map": ' + body + tail
    else:
        text = head + '\n  "guide_town_map": ' + body + "," + tail
    json.loads(text)
    CONFIG.write_text(text, encoding="utf-8")
    for line in block["tile_rows"]:
        print(line)


if __name__ == "__main__":
    sys.exit(main())
