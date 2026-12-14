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
