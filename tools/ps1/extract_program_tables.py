"""Reads the customer tables out of the PS program (SLPS_007.82) and writes
them into game/data/vertical_slice.json as `ps1_program_tables` (task #130).

Every number comes from the program's own data (CONFIRMED_BINARY, see
docs/research/ps1-executable-formulas-2026-09-26.md); the addresses are
listed next to each table below. What this project decides on top of them
(REMAKE_BALANCED_DEFAULT) is in the block's evidence_note.

    python3 tools/ps1/extract_program_tables.py
"""
import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "assets" / "raw" / "ps1_disc_analysis_v1" / "files" / "SLPS_007.82"
CONFIG = ROOT / "game" / "data" / "vertical_slice.json"

# The program's product order (msg 71-96) as this project's catalog ids.
PRODUCTS = [
    "cold_drink", "hot_drink", "alcohol", "bento", "bread", "instant_food", "snacks", "books", "tobacco",
    "ice_cream", "stationery", "electronics", "vegetables", "fish", "meat", "retort_food", "seasoning",
    "frozen_food", "oden", "daily_goods", "copy_paper", "parcel_delivery_form", "medicine", "underwear",
    "event_goods", "chinese_steamed_bun",
]
ARRIVALS = ["徒歩", "自転車", "バイク", "自動車"]
STAT_KEYS = [
    "shopping_importance", "price_sensitivity", "distance_sensitivity", "service_sensitivity", "stamina",
    "quickness", "manners", "focus", "weekday_share", "holiday_share",
]
# A visit row's look (msg 315-352) as this project's customer types
# (guide_customer_types.types). By name; ベビーカーの女性 has no type of its
# own in the guide's 21 and is filed under 子供連れのおばさん, as the guide's
# rows for the same visits are (REMAKE_BALANCED_DEFAULT).
SPRITE_TYPES = (
    ["female_college_student"] * 3 + ["college_student"] * 3 + ["salaryman"] * 4 + ["ol"] * 4
    + ["middle_aged_man"] * 2 + ["boy_middle_school_student", "boy_high_school_student",
    "girl_middle_school_student", "girl_high_school_student", "boy_elementary_student",
    "girl_elementary_student", "boy_kindergartner", "girl_kindergartner"] + ["elderly_man"] * 2
    + ["elderly_woman"] * 2 + ["middle_aged_woman"] * 4 + ["man_with_child", "woman_carrying_infant",
    "woman_with_child", "woman_with_child", "man_in_wheelchair", "man_on_crutches"]
)
# This project's town buildings (guide_town_map.building_catalog) as the
# program's building types (0x8009DA10, 56 bytes each). By name and size;
# the guide's A/B/C variants follow the program's records of the same name
# in order.
BUILDING_TYPES = {
    "police_box_building": 5, "fire_station_building": 6, "station_small": 7, "village_office": 9,
    "prefectural_office": 10, "metropolitan_government_office": 11, "kindergarten_building": 12,
    "elementary_school_building": 13, "middle_school_building": 14, "high_school_building": 15,
    "university_building": 16, "vocational_school_building": 17, "amusement_park_building": 18,
    "aquarium_building": 19, "zoo_building": 20, "large_park_building": 22, "game_center": 23,
    "company_small_a": 25, "company_small_b": 26, "company_small_c": 27, "company_large_a": 28,
    "house_small_a": 30, "house_small_b": 31, "house_small_c": 32, "house_medium_a": 34,
    "house_medium_b": 35, "house_large_c": 36, "gym_building": 38, "athletic_field_building": 39,
    "pool_building": 40, "event_hall_building": 41, "fast_food_a": 46, "fast_food_b": 47,
    "ramen_shop": 48, "soba_shop": 49, "izakaya_a": 50, "izakaya_b": 51, "izakaya_c": 52,
    "bookstore": 53, "toy_store": 54, "clothing_store": 55, "electronics_store": 56,
    # Task #139: the program town's buildings this project had no guide entry for.
    "pachinko_parlor": 24, "company_large_b": 29, "house_small_d": 33, "bathhouse": 37,
    "family_restaurant": 42, "family_restaurant_a": 43, "family_restaurant_b": 44, "restaurant": 45,
}
SEASONS = {0: "", 1: "summer", 2: "winter"}


def build_block(config):
    exe = EXE.read_bytes()

    def at(ram, size):
        start = ram - 0x80010000 + 0x800
        return exe[start:start + size]

    rows = []
    for index in range(144):
        raw = at(0x800A09D0 + 24 * index, 24)
        sprite, start, stay, money = struct.unpack("<4h", raw[:8])
        row = {
            "type": SPRITE_TYPES[sprite],
            "sprite_index": sprite,
            "start_hour": start,
            "start_minute": start * 60,
            "duration_minutes": stay,
            "budget_yen": money,
            "primary": PRODUCTS[raw[8]],
            "extras": [PRODUCTS[p] for p in raw[9:12] if p != 255],
            "arrival": ARRIVALS[raw[12]],
        }
        row.update(dict(zip(STAT_KEYS, struct.unpack("<10b", raw[13:23]))))
        rows.append(row)

    types = {}
    used_mixes = set()
    for catalog_id, type_index in BUILDING_TYPES.items():
        raw = at(0x8009DA10 + 56 * type_index, 56)
        width, height = struct.unpack("<2i", raw[24:32])
        mixes = list(struct.unpack("<5h", raw[42:52]))
        used_mixes.update(mixes)
        types[catalog_id] = {
            "program_type": type_index,
            "program_name": raw[:24].split(b"\0")[0].decode("shift_jis"),
            "size": [width, height],
            "mix_candidates": mixes,
        }
    mixes = []
    for mix_id in range(max(used_mixes) + 1):
        values = struct.unpack("<10h", at(0x8009FF1C + 20 * mix_id, 20))
        # Mix 136 (電気屋) also names row 144, one past the table's end
        # (the program would read whatever follows it); left out.
        mixes.append([
            [values[2 * k], values[2 * k + 1]] for k in range(5)
            if 0 <= values[2 * k] < len(rows) and values[2 * k + 1] > 0
        ])

    def hour_table(holiday):
        return [list(at(0x800A1BF4 + holiday * 576 + hour * 24, 24)) for hour in range(24)]

    holidays = [list(at(0x80099D84 + 4 * month, 4)) for month in range(1, 13)]
    thresholds = [list(struct.unpack("<4i", at(0x800994B0 + 16 * month, 16))) for month in range(12)]
    reach = list(struct.unpack("<4i", at(0x80099570, 16)))
    max_customers = list(struct.unpack("<6i", at(0x80099DB8, 24)))
    seasons = {}
    for index, product in enumerate(PRODUCTS):
        season = SEASONS[struct.unpack("<i", at(0x8009CE0C + 88 * index + 0x38, 4))[0]]
        if season:
            seasons[product] = season

    # The staff candidates (CONFIRMED_BINARY): DAT/TOWN0001.BIN after the
    # 17-byte header and the 60x50 town (8 bytes a square) holds 35 records of
    # 54 bytes (the same in all four towns). +2 name (msg 150+), +3 age, +4
    # female, +9 hourly wage (u16); +21.. the program's staff bytes +0x10..:
    # 体力 max/now, 教育, 機敏さ, 社交性, 学歴, then レジ/補充/接客/清掃/警備 and
    # their growth ceilings in the same order. The hire screen shows 体力, 学歴
    # (+0x15), 機敏さ, 社交性 (0x800703E4); the staff screen 教育 (+0x12) with
    # the five skills (0x8004A494).
    names = {int(line[:3]): line[4:].strip() for line in (ROOT / "assets" / "raw" / "ps1_disc_analysis_v1" / "text" / "MSG00.txt").read_text(encoding="utf-8").splitlines() if line[:3].isdigit()}
    by_name = {c["display_name"]: c["candidate_id"] for c in config["staff_candidates"]}
    # The guide transcription's two misread names (docs/research/ps1-disc-
    # analysis-crosscheck-2026-09-26.md).
    by_name["浜田裕子"] = by_name["浜田夕子"]
    by_name["杉村真智子"] = by_name["杉村真知子"]
    town = (ROOT / "assets" / "raw" / "ps1_disc_analysis_v1" / "files" / "DAT" / "TOWN0001.BIN").read_bytes()
    staff = {}
    for index in range(35):
        raw = town[17 + 24000 + 54 * index:17 + 24000 + 54 * (index + 1)]
        v = list(raw[21:37])
        name = names[150 + raw[2]]
        staff[by_name[name]] = {
            "display_name": name, "age_years": raw[3], "salary_yen_per_day_24h": (raw[9] | raw[10] << 8) * 24,
            "stamina": v[0], "education": v[2], "agility": v[3], "sociability": v[4], "academic_background": v[5],
            "register_skill": v[6], "replenishment_skill": v[7], "service_skill": v[8], "cleaning_skill": v[9],
            "security_skill": v[10], "register_skill_growth_ceiling": v[11],
            "replenishment_skill_growth_ceiling": v[12], "service_skill_growth_ceiling": v[13],
            "cleaning_skill_growth_ceiling": v[14], "security_skill_growth_ceiling": v[15],
        }

    # Task #136 (CONFIRMED_BINARY): the rival company. DAT/TOWN0001.BIN: the
    # header's two money figures (player, rival); after the 35 staff
    # records, ten 5080-byte store records (+4 owner bit 0x8000 and store
    # number, +8..+0x14 the site, +0xC68 評価, +0xC6C 人気, +0xC70 size, +0xC78
    # hours (msg 303+), +0xDD8 three staff numbers, +0x108 the fixture grid:
    # a word with bit 31 set and kind (bits 12-21) under 53 is a fixture).
    # The fixture table (0x80099F0C, 196 bytes a kind): +4 price, +8
    # maintenance an hour (the guide's per-day figures / 24).
    candidate_order = list(staff)
    hours_ids = ["24h", "10_18", "7_23", "10_2", "12_4", "19_11"]
    rival_stores = []
    layout_kinds = []
    store_base = 17 + 24000 + 54 * 35
    for slot in range(10):
        record = town[store_base + 5080 * slot:store_base + 5080 * (slot + 1)]
        owner = struct.unpack("<H", record[4:6])[0]
        if not record[0] or not owner & 0x8000:
            continue
        kinds = []
        for offset in range(0x108, 0xC68, 4):
            word = struct.unpack("<I", record[offset:offset + 4])[0]
            if word & 0x80000000 and (word >> 12) & 0x3FF < 53:
                kinds.append((word >> 12) & 0x3FF)
        layout_kinds.append(sorted(kinds))
        x0, y0, _x1, _y1 = struct.unpack("<4i", record[8:24])
        rival_stores.append({
            "store_no": owner & 0x7FFF, "program_site": [x0, y0],
            "rating": struct.unpack("<i", record[0xC68:0xC6C])[0],
            "popularity": struct.unpack("<i", record[0xC6C:0xC70])[0],
            "size_index": struct.unpack("<i", record[0xC70:0xC74])[0],
            "hours": hours_ids[struct.unpack("<i", record[0xC78:0xC7C])[0]],
            "staff": [candidate_order[i] for i in struct.unpack("<3h", record[0xDD8:0xDDE]) if i >= 0],
        })
    assert all(kinds == layout_kinds[0] for kinds in layout_kinds), "the rival stores share one layout"
    fixture_price = 0
    fixture_upkeep_per_hour = 0
    for kind in layout_kinds[0]:
        fixture_price += struct.unpack("<i", at(0x80099F0C + 196 * kind + 4, 4))[0]
        fixture_upkeep_per_hour += struct.unpack("<i", at(0x80099F0C + 196 * kind + 8, 4))[0]
    player_cash, rival_cash = struct.unpack("<2i", town[1:9])

    block = {
        "evidence_note": (
            "Task #130, CONFIRMED_BINARY (PS program SLPS_007.82, docs/research/ps1-executable-formulas-"
            "2026-09-26.md): the 144 visit rows (0x800A09D0), the customer mixes each town square carries "
            "(0x8009FF1C: visit row and head count), each building type's five candidate mixes (0x8009DA10), "
            "which visit rows may come at each hour on a weekday and on a holiday (0x800A1BF4, [hour][row "
            "start hour]), the holidays (0x80099D84, month x day of 4), the weather thresholds (0x800994B0, "
            "the same as weather.monthly_percentages), how far each arrival reaches (0x80099570), the most "
            "customer groups inside by store size (0x80099DB8) and the summer/winter goods (0x8009CE0C+0x38). "
            "REMAKE_BALANCED_DEFAULT: the program's squares each carry one of their building type's five "
            "candidate mixes (drawn when the map is made); this project's town (drawn from the guide's map) "
            "picks it from the square's position; ベビーカーの女性 rows count as 子供連れのおばさん; a "
            "rival store takes its hours, 人気 and サービス from its guide_data (CONFIRMED_OFFICIAL) or, "
            "for one opened during the game, the guide's rival figures below, sells at the list price, has "
            "every category it may sell (tobacco, alcohol and medicine only with the permit) and no parking; "
            "a group of n takes n units of an item only when the shelf still holds n; mix 136's pair for row 144 "
            "(past the table's end) is left out. Task #133, CONFIRMED_BINARY: the staff candidates' figures (DAT/TOWN0001.BIN) "
            "including 教育 (the staff screen's, not on the guide's cards), and staff growth (0x8003AA58): a "
            "task raises a skill by 1 with a chance of the manager's 学歴 out of 100, never past the staff "
            "member's own 教育/社交性/機敏さ, and past the skill's growth ceiling only 1 time in 16. Task #134, "
            "CONFIRMED_BINARY: the manager's reports (0x8003B570, the constants in manager_reports; the lines "
            "are the program's own strings at 0x80098F4C-0x800990A0). REMAKE_BALANCED_DEFAULT: an hour counts "
            "as dirty when the floor holds at least 30% of this project's dirt cap in walked-on squares (the "
            "program counts hours its floor is under 70% clean). Task #134, CONFIRMED_BINARY: the town's press "
            "(0x8003CEAC, town_press): every 2 minutes, 1 in 16384, when the town holds 10000 people or more "
            "and 5 stores or more, one of five: the コンビニ・コンテスト (highest 評価; prize 1000万円 per store "
            "in the town) or the magazine's 人気のある / 清潔な / サービスの良い / 安い お店 (highest 人気, 清掃, "
            "サービス, 100 - 値段%; the cheap one only when someone sells under the list price), ties drawn "
            "at random; the magazine raises the winner's manager's 学歴 and one more figure by 2 (never past "
            "100). The rival's 清掃 30 is the guide's figure for both its rival stores (task #140: a rival store's "
            "評価 and 人気 now move like the player's). Task #135, "
            "CONFIRMED_BINARY: robbery and fire (0x8003BF28, incidents), every 2 minutes for each of the "
            "player's stores whose 人気 is above its 警備, with 2000 or more visitors so far, last month's sales "
            "over 999999 yen, today's over 99999 yen, fixtures and goods worth over 99999 yen and a customer "
            "of マナー 30 or less inside: robbery when a roll mod 128 is 100 and no 交番 is within 7 squares "
            "(today's takings x 8 are taken and today's takings are wiped), fire when a roll mod 256 is 100 "
            "and no 消防署 is within 7 squares (every fixture but the register and the break room burns with "
            "its goods, the customers leave, every staff member's 体力 drops to 0, 人気 becomes 5; the "
            "damage shown is today's takings x 8). REMAKE_BALANCED_DEFAULT: the fire leaves this project's "
            "dirt at its cap (the program makes every empty floor tile dirty). Task #136, CONFIRMED_BINARY: the "
            "rival company (0x8002A8E0, rival_company; its money and first two stores from DAT/TOWN0001.BIN): "
            "on the 1st at 0:00 each rival store whose last month lost money adds a losing month (a month in "
            "profit starts again from 0); after 6 in a row it closes and its land and fixtures come back to the "
            "company -- the 本店 only once it is the company's last store, or in January when the player has 9 "
            "stores. Then, while the company has a store, 1 in 4: a new store with 1-3 unhired staff, random "
            "hours, a size by the most stores the town has had (under 3: small; under 6: up to medium), on a "
            "random free site, if the company can pay for land, building, fixtures and goods. "
            "REMAKE_BALANCED_DEFAULT: this project does not run the rival stores' floors, so a rival store's "
            "day sells each of its allocated customers the row's goods, and each extra as often as the 集中力 "
            "rule keeps it, at the list price, less their restock cost, its staff's wages and its fixtures' "
            "upkeep for its hours; a new store "
            "takes the same 2x2 site as the others, any free site (the program also needs a developed square), "
            "and pays no permits (which goods the rival layout carries is not read). Task #138, CONFIRMED_BINARY "
            "(0x800275F8): on the 1st at 0:00, when a roll mod 4 is at or under the town's number (初級 0), "
            "the rival company books the dearest advert it holds ten times the cost of, and pays for it on "
            "the advert's day and hour; a company (the player or the rival) holding over 15億円 gives "
            "everything above 10億円 to the town and each of its stores gains 5 評価 (donation). Where the "
            "program raises 人気 for an advert is not read, so the rival's advert changes no figure. Task #140, "
            "CONFIRMED_BINARY (0x800281A0, 0x80028E10): the monthly ★ check and the daily 人気 step run over "
            "every store in the program's list, the owner bit only choosing whether the rank message shows, so "
            "each rival store keeps its own 評価 (start 10) and 人気 (start 20), judged on its staff's 警備 "
            "(with the 交番/消防署 near it) and 清掃, its サービス, price and month's sales, and the donation's "
            "+5 reaches its stores. Analogy: its サービス is the guide's figure (staff alone give 14-15 against "
            "the guide's 30-31, so the guide's includes fixtures; 清掃 from staff is the guide's 30). "
            "REMAKE_BALANCED_DEFAULT: its month's sales are this project's rival takings (the allocated "
            "customers' goods at the list price) and its price the rival_store table's 100%."
        ),
        "visit_rows": rows,
        "customer_mixes": mixes,
        "building_types": types,
        "visit_hours": {"weekday": hour_table(0), "holiday": hour_table(1)},
        "holidays": holidays,
        "weather_thresholds": thresholds,
        "weather_value_bands": [[0, 0], [1, 19], [20, 39], [40, 59], [60, 79]],
        "arrival_reach_squares": dict(zip(ARRIVALS, reach)),
        "closeness_squares": [0, 110],
        "product_seasons": seasons,
        "max_customer_groups": {"small": max_customers[0], "medium": max_customers[2], "large": max_customers[4]},
        "spawn_every_game_minutes": 2,
        "spawn_chance_one_in": 4,
        "max_group_size": 5,
        "popularity_bonus": 20,
        "weather_importance_bonus": 20,
        "rival_store": {"price_percent": 100, "service": 30, "popularity": 20, "cleaning": 30, "parking": 0, "hours": "AM7:00〜PM11:00"},
        "staff_candidates": staff,
        "staff_growth": {"skill_caps": {
            "register_skill": "education", "service_skill": "sociability", "replenishment_skill": "agility",
            "cleaning_skill": "sociability", "security_skill": "education",
        }, "over_ceiling_chance_one_in": 16, "cleaning_while_restocking_below": 100,
            "anger_decline_chance_one_in": 3, "anger_rating_chance_one_in": 10},
        "manager_reports": {
            "count_reset_every_hours": 4, "angry_divisor": 5, "angry_add": 1, "missed_divisor": 4,
            "missed_add": 5, "detailed_from_academic": 70, "dirty_hours": 4, "dirty_below_clean_percent": 70,
            "sales_report_one_in": 8192, "selling_well_at_least": 200, "selling_badly_under": 6,
        },
        "incidents": {
            "robbery_roll": [128, 100], "fire_roll": [256, 100], "min_visitor_heads": 2000,
            "min_last_month_sales_yen": 1_000_000, "min_today_sales_yen": 100_000, "min_assets_yen": 100_000,
            "max_manners": 30, "blocked_within_squares": 7, "robbery_blocked_by": "交番",
            "fire_blocked_by": "消防署", "loss_day_multiple": 8, "popularity_after_fire": 5,
            "fire_spares": ["checkout", "break_room"],
        },
        "rival_company": {
            "start_cash_yen": rival_cash, "player_start_cash_yen": player_cash, "start_stores": rival_stores,
            "layout_fixture_kinds": layout_kinds[0], "layout_fixture_price_yen": fixture_price,
            "layout_upkeep_yen_per_hour": fixture_upkeep_per_hour,
            "loss_months_to_withdraw": 6, "open_chance_one_in": 4, "staff_count": [1, 3],
            "hours_choices": hours_ids, "head_closes_with_player_stores": 9, "head_closes_in_month": 1,
            "size_choices_by_most_stores": [[3, 2], [6, 4], [99, 6]],
            "town_number": town[0], "promotion_cash_multiple": 10,
        },
        "donation": {"above_yen": 1_500_000_000, "keep_yen": 1_000_000_000, "rating_gain": 5},
        "town_press": {
            "chance_one_in": 16384, "min_town_heads": 10000, "min_stores": 5, "prize_yen_per_store": 10_000_000,
            "manager_raise": 2, "kinds": ["contest", "popular", "clean", "service", "cheap"],
            "raises": {
                "popular": ["academic_background", "education"], "clean": ["academic_background", "agility"],
                "service": ["academic_background", "sociability"], "cheap": ["academic_background", "stamina"],
            },
        },
    }
    assert thresholds == [
        [sum(month[:k + 1]) for k in range(4)] for month in config["weather"]["monthly_percentages"]
    ], "the program's weather thresholds must match weather.monthly_percentages"
    return block


def main():
    text = CONFIG.read_text(encoding="utf-8")
    block = build_block(json.loads(text))
    rows = block["visit_rows"]
    start = text.find('\n  "ps1_program_tables": ')
    if start >= 0:
        # Cut out only this block: up to the next top-level key, or the
        # closing brace when it is the last one.
        following = re.search(r'\n  "[^"]+": ', text[start + 1:])
        if following is None:
            text = text[:start].rstrip().rstrip(",") + "\n}\n"
        else:
            text = text[:start] + text[start + 1 + following.start():]
    body = json.dumps(block, ensure_ascii=False, indent=2)
    # Lists of plain numbers on one line.
    body = re.sub(r"\[[\s\d,.-]*\]", lambda m: "[" + ", ".join(m.group(0)[1:-1].split()).replace(",,", ",") + "]", body)
    body = "\n".join("  " + line for line in body.splitlines()).lstrip()
    head = text.rstrip()
    assert head.endswith("}")
    text = head[:-1].rstrip() + ',\n  "ps1_program_tables": ' + body + "\n}\n"
    assert json.loads(text)["ps1_program_tables"] == json.loads(json.dumps(block))
    CONFIG.write_text(text, encoding="utf-8")
    print("visit rows %d, mixes %d, building types %d" % (
        len(rows), len(block["customer_mixes"]), len(block["building_types"])))


if __name__ == "__main__":
    main()
