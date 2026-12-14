"""
Names for files that carry none: party bodies and weapons, by their file code.

The battle file table lists, from index 311, each party member's bodies (dXcNNN) then
weapons (dXwNNN), X being the character; NNN counts bodies and weapons separately across
the whole table. CODES below is that list as it is on every disc (entries a disc doesn't
have are size 0 there).
"""

CHARACTERS = {
    "0": "Squall", "1": "Zell", "2": "Irvine", "3": "Quistis", "4": "Rinoa", "5": "Selphie",
    "6": "Seifer", "7": "Edea", "8": "Laguna", "9": "Kiros", "a": "Ward",
}

# battle table index 311 onwards
PARTY_FIRST = 311
CODES = [
    "d0c000", "d0c001", "d0w000", "d0w001", "d0w002", "d0w003", "d0w004", "d0w005", "d0w006",
    "d1c002", "d1c003", "d1c004", "d1w008", "d1w009", "d1w010", "d1w011",
    "d2c006", "d2w013", "d2w014", "d2w015", "d2w016",
    "d3c007", "d3w018", "d3w019", "d3w020", "d3w021",
    "d4c009", "d4w023", "d4w024", "d4w025", "d4w026", "d4w027",
    "d5c011", "d5c012", "d5w028", "d5w029", "d5w030", "d5w031",
    "d6c014", "d6w033",
    "d7c016",
    "d8c017", "d8c018", "d8w035",
    "d9c019", "d9c020", "d9w037",
    "dac021", "dac022", "daw039",
]

BODIES = {
    "d0c000": "Squall", "d0c001": "Squall (SeeD Uniform)",
    "d1c003": "Zell", "d1c004": "Zell (SeeD Uniform)",
    "d2c006": "Irvine", "d3c007": "Quistis", "d4c009": "Rinoa",
    "d5c011": "Selphie", "d5c012": "Selphie (SeeD Uniform)",
    "d6c014": "Seifer", "d7c016": "Edea",
    "d8c017": "Laguna", "d8c018": "Laguna (Galbadian Soldier)",
    "d9c019": "Kiros", "d9c020": "Kiros (Galbadian Soldier)",
    "dac021": "Ward", "dac022": "Ward (Galbadian Soldier)",
}

WEAPONS = {
    "d0w000": "Revolver", "d0w001": "Shear Trigger", "d0w002": "Cutting Trigger",
    "d0w003": "Flame Saber", "d0w004": "Twin Lance", "d0w005": "Punishment", "d0w006": "Lion Heart",
    "d1w008": "Metal Knuckle", "d1w009": "Maverick", "d1w010": "Gauntlet", "d1w011": "Ehrgeiz",
    "d2w013": "Valiant", "d2w014": "Ulysses", "d2w015": "Bismarck", "d2w016": "Exeter",
    "d3w018": "Chain Whip", "d3w019": "Slaying Tail", "d3w020": "Red Scorpion", "d3w021": "Save the Queen",
    "d4w023": "Pinwheel", "d4w024": "Valkyrie", "d4w025": "Rising Sun", "d4w026": "Cardinal",
    "d4w027": "Shooting Star",
    "d5w028": "Flail", "d5w029": "Morning Star", "d5w030": "Crescent Wish", "d5w031": "Strange Vision",
    "d6w033": "Hyperion", "d8w035": "Machine Gun", "d9w037": "Katal", "daw039": "Harpoon",
}


def party_code(index):
    i = index - PARTY_FIRST
    return CODES[i] if 0 <= i < len(CODES) else None


def body_name(code):
    return BODIES.get(code) or f"{CHARACTERS.get(code[1], 'Party')} {code}"


def weapon_name(code):
    owner = CHARACTERS.get(code[1], "Party")
    return f"{owner} - {WEAPONS.get(code, code)}"


# Field main character models (main_chr/dNNN.mch), by the character they show. Several
# files per character: outfits (SeeD uniform, Galbadian uniform...) and special-purpose
# versions, which keep their file code in the name.
FIELD_MAIN = {}
for _char, _codes in (
        ("Squall", (0, 1, 2, 3, 4, 5, 6, 7, 49, 52, 53, 60)),
        ("Zell", (9, 10, 11, 12, 14, 69)),
        ("Irvine", (15, 16, 17, 70)),
        ("Quistis", (18, 19, 20, 21, 50, 68)),
        ("Rinoa", (22, 23, 24, 25, 26, 51, 61, 67, 75)),
        ("Selphie", (27, 28, 29, 30, 66)),
        ("Seifer", (32, 33, 34, 35, 36, 37, 65)),
        ("Edea", (40, 41, 42, 74)),
        ("Laguna", (43, 44, 62, 71)),
        ("Kiros", (45, 46, 63, 72)),
        ("Ward", (47, 48, 64, 73)),
        ("Child", (54, 55, 56, 57, 58, 59))):
    for _c in _codes:
        FIELD_MAIN[f"d{_c:03d}"] = _char


def field_main_name(code):
    return f"{FIELD_MAIN.get(code, 'Character')} {code}"


# Battle stage locations, from the OpenVIII project's stage list (OpenVIII_CPP_WIP,
# raw_docs/source/battle/stage/x.md), spelling fixed. "(UNUSED?)" marks stages no
# encounter seems to use.
STAGES = {
    "a0stg000": "Balamb Garden Quad",
    "a0stg001": "Dollet Bridge",
    "a0stg002": "Dollet Transmission Tower path",
    "a0stg003": "Dollet Transmission Tower (Top)",
    "a0stg004": "Dollet Transmission Tower (Elevator)",
    "a0stg005": "Dollet Transmission Tower (Elevator (UNUSED?))",
    "a0stg006": "Dollet City",
    "a0stg007": "Balamb Garden entrance gate",
    "a0stg008": "Balamb Garden 1st Floor Hall",
    "a0stg009": "Balamb Garden 2nd Floor Corridor",
    "a0stg010": "Balamb Garden Quad (Balamb raid version)",
    "a0stg011": "Balamb Garden Outer Corridor",
    "a0stg012": "Balamb Garden Training Center (elevator zone)",
    "a0stg013": "Balamb Garden Norg's Floor",
    "a0stg014": "Balamb Garden Underground Levels (Tube)",
    "a0stg015": "Balamb Garden Underground levels",
    "a0stg016": "Balamb Garden Underground levels (Oilboyle)",
    "a0stg017": "Timber Pub Area",
    "a0stg018": "Timber Maniacs square",
    "a0stg019": "Train (Deling Presidential Wagon)",
    "a0stg020": "Deling City Sewers",
    "a0stg021": "Deling City (Caraway Residence secret exit)",
    "a0stg022": "Balamb Garden Class Room",
    "a0stg023": "Galbadia Garden Corridor",
    "a0stg024": "Galbadia Garden Corridor 2",
    "a0stg025": "Galbadia Missile Base",
    "a0stg026": "Deep Sea Research Center (Bahamut)",
    "a0stg027": "Balamb Town (Balamb Hotel road)",
    "a0stg028": "Balamb Town (Balamb Hotel Hall)",
    "a0stg029": "(UNUSED?)",
    "a0stg030": "Fire Cavern (path)",
    "a0stg031": "Fire Cavern (Ifrit Lair)",
    "a0stg032": "Galbadia Garden Hall",
    "a0stg033": "Galbadia Garden Auditorium (Seifer battle CD2)",
    "a0stg034": "Galbadia Garden Auditorium 2 (Seifer + Edea CD2)",
    "a0stg035": "Galbadia Garden Corridor",
    "a0stg036": "Galbadia Garden (Ice Hockey Field)",
    "a0stg037": "Ultimecia - griever",
    "a0stg038": "Ultimecia - last form",
    "a0stg039": "Desert Prison (UNUSED?)",
    "a0stg040": "Desert Prison",
    "a0stg041": "Esthar City (road)",
    "a0stg042": "Desert Prison (Top)",
    "a0stg043": "Esthar City (road2)",
    "a0stg044": "Missile Base Inside (UNUSED?)",
    "a0stg045": "Missile Base? Inside (UNUSED?)",
    "a0stg046": "Missile Base Control room",
    "a0stg047": "Winhill Village main square",
    "a0stg048": "Tomb of the Unknown King (Corridor)",
    "a0stg049": "Esthar City (road 3)",
    "a0stg050": "Tomb of the Unknown King (Boss Fight)",
    "a0stg051": "Fisherman Horizon (Road)",
    "a0stg052": "Fisherman Horizon (Train Station Square)",
    "a0stg053": "Desert Prison Cell (UNUSED?)",
    "a0stg054": "Salt Lake",
    "a0stg055": "Ultima Weapon Stage",
    "a0stg056": "Salt Lake 2",
    "a0stg057": "Esthar Road",
    "a0stg058": "Ultimecia's Castle (bridge)",
    "a0stg059": "Esthar (road)",
    "a0stg060": "Sorceress memorial",
    "a0stg061": "Lunatic Pandora laboratory",
    "a0stg062": "Lunatic Pandora (Ragnarok break-in)",
    "a0stg063": "Lunatic Pandora",
    "a0stg064": "Lunatic Pandora",
    "a0stg065": "Lunatic Pandora",
    "a0stg066": "Lunatic Pandora",
    "a0stg067": "Lunatic Pandora (elevators)",
    "a0stg068": "Lunatic Pandora (Seifer battle)",
    "a0stg069": "Lunatic Pandora (Adel)",
    "a0stg070": "(Centra excavation site)",
    "a0stg071": "(Centra excavation site)",
    "a0stg072": "(Centra excavation site)",
    "a0stg073": "(Centra excavation site)",
    "a0stg074": "(Centra excavation site)",
    "a0stg075": "(Centra excavation site)",
    "a0stg076": "Centra Ruins (Lower Level)",
    "a0stg077": "Centra Ruins (Tower Level)",
    "a0stg078": "Centra Ruins (Tower Level)",
    "a0stg079": "Centra Ruins (Odin Room)",
    "a0stg080": "Centra excavation site (Entrance)",
    "a0stg081": "Trabia Canyon",
    "a0stg082": "Ragnarok",
    "a0stg083": "Ragnarok",
    "a0stg084": "Diablos lair",
    "a0stg085": "Deep Sea Research Center (Entrance)",
    "a0stg086": "Deep Sea Research Center",
    "a0stg087": "Deep Sea Research Center",
    "a0stg088": "Deep Sea Research Center",
    "a0stg089": "Deep Sea Research Center",
    "a0stg090": "Deep Sea Research Center",
    "a0stg091": "Deep Sea Research Center",
    "a0stg092": "Worm-like witch battle scene",
    "a0stg093": "Esthar - Shop site",
    "a0stg094": "Tear's Point",
    "a0stg095": "Esthar",
    "a0stg096": "Ultimecia's Castle",
    "a0stg097": "Ultimecia's Castle",
    "a0stg098": "Ultimecia's Castle",
    "a0stg099": "Ultimecia's Castle",
    "a0stg100": "Deling City (Edea's Room)",
    "a0stg101": "Balamb Plains",
    "a0stg102": "Desert Canyon",
    "a0stg103": "Desert",
    "a0stg104": "Snow-Covered Plains",
    "a0stg105": "Forest",
    "a0stg106": "Snow-Covered Forest",
    "a0stg107": "Beach",
    "a0stg108": "Snow Beach",
    "a0stg109": "Esthar City",
    "a0stg110": "Esthar City",
    "a0stg111": "Landscape - Dirt Ground",
    "a0stg112": "Landscape - Grass Ground",
    "a0stg113": "Landscape - Dirt Ground",
    "a0stg114": "Landscape - Snow Covered Mountains",
    "a0stg115": "Esthar City",
    "a0stg116": "Esthar City",
    "a0stg117": "Landscape",
    "a0stg118": "Esthar City",
    "a0stg119": "Esthar City",
    "a0stg120": "Ultimecia's Castle",
    "a0stg121": "Ultimecia's Castle",
    "a0stg122": "Ultimecia's Castle",
    "a0stg123": "Ultimecia's Castle",
    "a0stg124": "Ultimecia's Castle",
    "a0stg125": "Ultimecia's Castle",
    "a0stg126": "Ultimecia's Castle",
    "a0stg127": "Ultimecia's Castle",
    "a0stg128": "Landscape",
    "a0stg129": "Landscape",
    "a0stg130": "Landscape",
    "a0stg131": "Landscape",
    "a0stg132": "Landscape",
    "a0stg133": "Landscape",
    "a0stg134": "Esthar City",
    "a0stg135": "Landscape",
    "a0stg136": "Landscape (beach night)",
    "a0stg137": "Deling City (Edea's Room)",
    "a0stg138": "Ultimecia's Castle",
    "a0stg139": "Ultimecia's Castle (Tiamat)",
    "a0stg140": "Ultimecia's Castle",
    "a0stg141": "Ultimecia's Castle",
    "a0stg142": "Ultimecia's Castle",
    "a0stg143": "Esthar City",
    "a0stg144": "Lunatic Pandora Lab",
    "a0stg145": "Lunatic Pandora Lab",
    "a0stg146": "Sorceress memorial",
    "a0stg147": "Edea Dollet stage DISC 1 final battle",
    "a0stg148": "Tomb of the Unknown King (Boss Fight)",
    "a0stg149": "Prison control room",
    "a0stg150": "Landscape",
    "a0stg151": "Landscape",
    "a0stg152": "Balamb Garden (External Corridor)",
    "a0stg153": "Balamb Garden (External Corridor)",
    "a0stg154": "Balamb Garden (External Corridor)",
    "a0stg155": "Balamb Garden (External Corridor)",
    "a0stg156": "Balamb Garden (External Corridor)",
    "a0stg157": "Landscape",
    "a0stg158": "Landscape",
    "a0stg159": "Landscape",
    "a0stg160": "Debug UV tile stage (UNUSED)",
    "a0stg161": "Landscape",
    "a0stg162": "Landscape",
}


def stage_name(code):
    return STAGES.get(code, "")
