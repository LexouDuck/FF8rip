"""
Names for files that carry none: party bodies and weapons, by their file code.

The battle file table lists, from index 311, each party member's bodies (dXcNNN) then
weapons (dXwNNN), X being the character; NNN counts bodies and weapons separately across
the whole table. CODES below is that list as it is on every disc (entries a disc doesn't
have are size 0 there).
"""
import re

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


# Magic files: the battle table entries from index 361 up to the overlays, by their file
# names on the PC version (from the FF8 decompilation project's disc map; "-" = no file).
# A magic "group" magNNN holds an effect's files; the effect's id is NNN + 1. The magic
# overlays follow: magNNN.ovl is entry 767 + NNN.
MAG_FIRST = 361
MAG_OVL_BASE = 767
MAG_FILES = """
ma8def_0.tim ma8def_1.tim ma8def_2.tim ma8def_p.0 ma8def_p.1 ma8def_p.2 ma8def_p.3
mag005_b.02 mag005_b.03 mag005_b.04 mag005_b.05 mag005_b.06 mag005_b.07 mag005_b.08
mag005_b.09 mag005_b.10 mag005_b.11 mag005_b.12 mag005_b.13 mag005_b.14 mag005_b.15
mag005_b.16 mag005_b.17 mag007_b.1s0 mag007_b.1s1 mag007_b.1s2 mag007_b.1t0 mag007_b.1t1
mag046_b.1t0 mag046_b.1t1 mag046_b.1t2 mag064_h.00 mag064_h.01 mag064_h.02 mag064_h.03
mag076_b.02 mag078_b.1s0 mag078_b.1s1 mag078_b.1s2 mag078_b.1s3 mag078_b.1t0
mag078_b.9m0 mag084_b.1t0 mag084_b.1t1 mag084_b.1t2 mag085_b.1t0 mag085_b.1t1
mag086_b.1s0 mag086_b.1t0 mag086_b.1t1 mag087_b.1p0 mag087_b.1r0 mag087_b.1r1
mag087_b.1s0 mag087_b.1t0 mag087_b.1t1 mag089_b.1t0 mag089_b.1z0 mag094_b.1s0
mag094_b.1t0 mag094_b.1t1 mag094_b.1t2 mag094_b.1t3 mag094_b.1t4 mag094_b.1t5
mag094_b.2e0 mag094_b.2p0 mag094_b.2r0 mag094_b.2r1 mag094_b.2s0 mag094_b.2s1
mag094_b.2s2 mag094_b.2s3 mag094_b.2z0 mag094_b.3p0 mag094_b.3s0 mag094_b.3t0
mag094_b.3t1 mag095_b.1t0 mag095_b.1t1 mag095_b.1t2 mag095_b.1t3 mag096_b.1t0
mag096_b.1t1 mag096_b.1t2 mag096_b.2s0 mag096_b.2t0 mag096_b.2t1 mag096_b.3p0
mag096_b.3s0 mag096_b.3s1 mag096_b.3t0 mag096_b.3t1 mag096_b.3t2 mag096_b.1t0
mag096_b.1t1 mag096_b.1t2 mag096_b.2s0 mag096_b.2t0 mag096_b.2t1 mag097_b.3p0
mag096_b.3s0 mag097_b.3s1 mag097_b.3s2 mag097_b.3t0 mag097_b.3t1 mag097_b.3t2
mag097_b.3t3 mag096_b.1t0 mag096_b.1t1 mag096_b.1t2 mag096_b.2s0 mag096_b.2t0
mag096_b.2t1 mag096_b.3s0 mag098_b.3s1 mag098_b.3s2 mag098_b.3t0 mag098_b.3t1
mag098_b.4p0 mag098_b.4r0 mag098_b.4r1 mag098_b.4s0 mag098_b.4s1 mag098_b.4s2
mag098_b.4t0 mag098_b.4t1 mag098_b.4t2 mag098_b.4t3 mag096_b.1t0 mag096_b.1t1
mag096_b.1t2 mag096_b.2s0 mag096_b.2t0 mag096_b.2t1 mag099_b.3p0 mag096_b.3s0
mag099_b.3t0 mag099_b.4e0 mag099_b.4t0 mag099_b.4t1 mag099_b.5p0 mag099_b.5s0
mag099_b.5t0 mag099_b.5t1 mag115_h.00 mag115_h.01 mag115_h.02 mag115_h.03 mag115_h.04
mag115_h.05 mag115_h.06 mag115_h.07 mag115_h.08 mag115_h.09 mag115_h.10 mag115_h.11
mag115_h.12 mag115_h.13 mag115_h.14 mag115_h.15 mag115_h.16 mag115_h.17 mag115_h.18
mag115_h.19 mag115_h.20 mag115_h.21 mag115_h.22 mag139_h.00 mag139_h.01 mag139_h.02
mag139_h.03 mag139_h.04 mag139_h.05 mag139_h.06 mag139_h.07 mag139_h.08 mag161_a.dat
mag163_a.dat mag163_b.dat mag164_a.dat mag164_b.dat mag164_c.dat mag184_d.dat
mag184_e.dat mag184_f.dat mag184_g.dat mag184_h.dat mag184_i.dat mag186_a.dat
mag186_b.dat mag186_c.dat mag186_d.dat mag186_e.dat mag186_f.dat mag190_a.dat
mag190_b.dat mag190_c.dat mag190_d.dat mag190_e.dat mag190_f.dat mag190_g.dat
mag199_a.dat mag199_b.dat mag199_c.dat mag200_b.02 mag200_b.03 mag200_b.04 mag200_b.05
mag200_b.06 mag200_b.07 mag200_b.08 mag200_b.09 mag200_b.10 mag200_b.11 mag200_b.12
mag201_b.02 mag201_b.03 mag201_b.04 mag201_b.05 mag201_b.06 mag201_b.07 mag201_b.08
mag201_b.09 mag201_b.10 mag201_b.11 mag201_b.12 mag201_b.13 mag201_b.14 mag201_b.15
mag201_b.16 mag201_b.17 mag201_b.18 mag201_b.19 mag201_b.20 mag201_b.21 mag201_b.22
mag201_b.23 mag201_b.24 mag201_b.25 mag201_b.26 mag201_b.27 mag201_b.28 mag201_b.29
mag201_b.30 mag201_b.31 mag201_b.32 mag201_b.33 mag201_b.34 mag201_b.35 mag201_b.36
mag201_b.37 mag201_b.38 mag201_b.33 mag202_b.02 mag202_b.03 mag202_b.04 mag202_b.05
mag202_b.06 mag202_b.07 mag202_b.08 mag202_b.09 mag202_b.10 mag202_b.11 mag202_b.12
mag203_b.02 mag203_b.03 mag203_b.04 mag203_b.05 mag203_b.06 mag203_b.07 mag203_b.08
mag202_b.05 mag203_b.10 mag203_b.11 mag203_b.12 mag203_b.13 mag203_b.14 mag203_b.15
mag204_b.02 mag204_b.03 mag204_b.04 mag204_b.05 mag204_b.06 mag204_b.07 mag204_b.08
mag204_b.09 mag204_b.10 mag204_b.11 mag205_b.02 mag205_b.03 mag205_b.04 mag205_b.05
mag205_b.06 mag205_b.07 mag205_b.08 mag205_b.09 mag205_b.10 mag205_b.11 mag205_b.12
mag205_b.13 mag205_b.14 mag205_b.15 mag205_b.16 mag205_b.17 mag205_b.18 mag205_b.19
mag205_b.20 mag205_b.21 mag205_b.22 mag205_b.23 mag205_b.24 mag205_b.25 mag205_b.26
mag205_b.27 mag205_b.28 mag205_b.29 mag205_b.30 mag205_b.31 mag205_b.32 mag205_b.33
mag205_b.34 mag205_b.35 mag205_b.36 mag205_b.37 mag205_b.38 mag205_b.39 mag205_b.40
mag205_b.41 mag205_b.42 mag205_b.29 mag205_b.30 mag205_b.45 mag205_b.46 mag205_b.47
mag205_b.48 mag205_b.49 mag205_b.50 mag205_b.51 mag205_b.52 mag205_b.53 mag205_b.54
mag205_b.55 mag205_b.56 mag209_h.00 mag217_a.dat mag217_b.dat mag217_c.dat mag217_d.dat
mag217_e.dat mag218_b.02 mag218_b.03 mag218_b.04 mag250_h.00 mag260_b.02 mag273_h.00
mag273_h.01 mag277_h.00 mag277_h.01 mag290_h.00 mag290_h.01 mag290_h.02 mag290_h.03
mag290_h.04 mag290_h.05 mag290_h.06 mag290_h.07 mag324_h.00 mag324_h.01 mag324_h.02
mag324_h.03 mag324_h.04 mag324_h.05 mag324_h.06 mag324_h.07 mag324_h.08 mag324_h.09
mag325_a.dat mag325_b.dat mag325_c.dat mag325_d.dat mag325_e.dat mag325_f.dat
mag325_g.dat mag325_h.dat mag326_a.dat mag326_b.dat mag326_c.dat mag326_d.dat
mag326_e.dat mag326_f.dat mag326_g.dat mag326_h.dat mag326_k.dat mag327_h.dat
mag328_g.dat mag328_h.dat mag329_h.dat mag088_b.1t0 mag337_h.t01 mag337_h.t02
mag337_h.t03 mag337_h.t04 mag337_h.t05 mag337_h.t06 mag999_a.dat r0win.dat
""".split()


def mag_file(index):
    k = index - MAG_FIRST
    if 0 <= k < len(MAG_FILES) and MAG_FILES[k] != "-":
        return MAG_FILES[k]
    if index > MAG_OVL_BASE:
        return f"mag{index - MAG_OVL_BASE:03d}.ovl"
    return None


def mag_group(name):
    m = re.match(r"mag(\d{3})", name or "")
    return int(m.group(1)) if m else None


# Summoned creatures by effect id (FF8 Modding Wiki, "Summon Creature Models").
SUMMONS = {95: "Siren", 96: "MiniMog", 116: "Quezacotl", 140: "Phoenix", 185: "Shiva",
           187: "Odin", 191: "Doomtrain", 199: "Cactuar", 218: "Gilgamesh", 278: "Carbuncle",
           291: "Pandemona", 325: "Diablos", 326: "Odin (Zantetsuken Reverse)",
           338: "Moomba", 83: "Cherub", 84: "Angel Wings", 90: "Tonberry"}
SUMMONS.update({k: "Death Reaper" for k in (8, 14, 74, 345)})
SUMMONS.update({k: "Angelo" for k in (86, 87, 88, 89, 91, 92, 93, 94)})
SUMMONS.update({k: "Boko" for k in (97, 98, 99, 100)})
SUMMONS.update({k: "Gilgamesh" for k in (327, 328, 329, 330)})
# the GFs with a cinematic summon (their models are bare sections, see summon.loose)
SUMMONS.update({6: "Leviathan", 201: "Ifrit", 202: "Bahamut", 203: "Cerberus", 204: "Alexander",
                205: "Brothers", 206: "Eden"})


# files whose creature isn't the effect's main one
SUMMON_FILES = {"mag099_b.4e0": "Fat Chocobo", "mag325_h.dat": "Gilgamesh (arm)", "mag326_b.dat": "Gilgamesh (cape)",
                "mag326_e.dat": "Gilgamesh (helmet and cape)",
                "mag204_b.03": "Minotaur", "mag205.ovl": "Sacred", "mag202.ovl": "Bahamut head"}
# summoned models that go in the folder of another one: the GFs that are also fought as
# bosses share their boss model's folder (as <name>_summon), effect pieces their GF's
SUMMON_WITH = {"Ifrit": "Ifrit", "Bahamut": "Bahamut", "Bahamut head": "Bahamut",
               "Cerberus": "Cerberus", "Minotaur": "Minotaur", "Sacred": "Sacred",
               "Leviathan": "Leviathan", "Leviathan water A": "Leviathan",
               "Leviathan water B": "Leviathan", "Leviathan water C": "Leviathan",
               "Diablos sphere": "Diablos", "Gilgamesh cape strip": "Gilgamesh (helmet and cape)"}


# props of the summons, by (magic file, n-th model in it)
SUMMON_PROPS = {("mag088.ovl", 1): "Angelo bone",
                ("mag218.ovl", 0): "Zantetsuken", ("mag326.ovl", 0): "Zantetsuken",
                ("mag327.ovl", 0): "Zantetsuken", ("mag327.ovl", 1): "Masamune",
                ("mag327.ovl", 2): "Excalibur", ("mag327.ovl", 3): "Excalipoor",
                ("mag324_h.02", 1): "Diablos sphere",
                ("mag326_e.dat", 1): "Gilgamesh cape strip", ("mag326_e.dat", 2): "Gilgamesh cape strip",
                ("mag326_e.dat", 3): "Gilgamesh cape strip", ("mag326_e.dat", 4): "Gilgamesh cape strip",
                ("mag005_b.02", 0): "Leviathan water A", ("mag005_b.02", 1): "Leviathan water B",
                ("mag006.ovl", 0): "Leviathan water C"}


def summon_name(file_name):
    """Creature in a magic file (magNNN_x.yy: effect NNN + 1; magNNN.ovl: effect NNN)."""
    if file_name in SUMMON_FILES:
        return SUMMON_FILES[file_name]
    g = mag_group(file_name)
    if g is None:
        return None
    return SUMMONS.get(g if file_name.endswith(".ovl") else g + 1)


# Output sorting (the folder layout of the Models Resource upload). Monsters are ENEMY
# unless listed here: bosses by in-game name, plus the few placeholders.
BOSSES = {
    "NORG", "Abadon", "Adel", "Bahamut", "BGH251F2", "Biggs", "Minotaur", "Sacred",
    "Catoblepas", "Cerberus", "Diablos", "Edea", "Elvoret", "Fake President", "Fujin",
    "Gargantua", "Gerogero", "Granaldo", "Helix", "Ifrit", "Iguion", "Jumbo Cactuar",
    "Krysta", "Mobile Type 8", "NORG Pod", "Odin", "Oilboyle", "Omega Weapon", "Raijin",
    "Raldo", "Red Giant", "Seifer", "Gunblade", "Sphinxara", "Sphinxaur", "Tiamat",
    "Tonberry King", "Trauma", "Droma", "Tri-Point", "Ultima Weapon", "Ultimecia",
    "Wedge", "X-ATM092",
}
UNUSED_MONSTERS = {"Dummy"}
# folder prefixes for bosses whose name alone doesn't say who they are
BOSS_PREFIX = {"Minotaur": "Brothers ", "Sacred": "Brothers ", "Gunblade": "Seifer "}
UNUSED_STAGES = {"a0stg005", "a0stg039", "a0stg044", "a0stg045", "a0stg053", "a0stg160"}
PARTY_CHARACTERS = {"Squall", "Zell", "Irvine", "Quistis", "Rinoa", "Selphie", "Seifer", "Edea",
                    "Laguna", "Kiros", "Ward"}


def monster_folder(name):
    """(top folder, folder name prefix) of a monster."""
    if name in UNUSED_MONSTERS:
        return "UNUSED", ""
    if name in BOSSES:
        return "BOSS", BOSS_PREFIX.get(name, "")
    return "ENEMY", ""


# Field models: the bosses' field models (BOSS_FIELD/<name>/nNNN.*), and models named by
# hand (by code, or by the first 6 hex digits of their hash when they have no code):
# code or hash -> (top folder, folder name).
FIELD_BOSSES = {
    "n000": "X-ATM092", "n001": "Granaldo", "n002": "Ifrit", "n003": "Brothers Sacred",
    "n004": "Iguion", "n005": "Brothers Minotaur", "n006": "BGH251F2",
    "n007": "BGH251F2 Damaged", "n008": "Ruby Dragon", "n009": "Cerberus", "n010": "Odin",
    "n013": "Oilboyle", "n014": "Abadon", "n015": "Mobile Type 8", "n017": "Propagator Red",
    "n018": "Propagator Purple", "n019": "Propagator Green", "n020": "Propagator Yellow",
    "n021": "Sphinxaur", "n022": "Tri-Point", "n023": "Krysta", "n026": "Vysage",
    "n027": "Trauma", "n028": "Red Giant", "n029": "Tiamat", "n030": "Catoblepas",
    "n031": "Omega Weapon",
}
FIELD_NAMED = {
    "o000": ("OBJECT", "Ramp"),
    # objects named by looking at them (only those in the development samples)
    "o002": ("OBJECT", "Save Point"),
    "o006": ("OBJECT", "Placeholder Triangle"),
    "o007": ("OBJECT", "Bus"),
    "o011": ("OBJECT", "Train Teal"),
    "o012": ("OBJECT", "Seagulls"),
    "o017": ("OBJECT", "Military Truck"),
    "o021": ("OBJECT", "Missile Carrier"),
    "o026": ("OBJECT", "Lift Platform"),
    "o030": ("OBJECT", "Ceiling Fan"),
    "o031": ("OBJECT", "Poster"),
    "o035": ("OBJECT", "Wooden Posts"),
    "o040": ("OBJECT", "Train Black"),
    "o046": ("OBJECT", "Train Orange"),
    "o048": ("OBJECT", "Map"),
    "o049": ("OBJECT", "Basket"),
    "o057": ("OBJECT", "Manhole Cover"),
    "o065": ("OBJECT", "Sniper Rifle"),
    "o066": ("OBJECT", "Car Green"),
    "o067": ("OBJECT", "Floor Hatch"),
    "o068": ("OBJECT", "Machine Platform Blue"),
    "o073": ("OBJECT", "Glass Canopy"),
    "o075": ("OBJECT", "Car Brown"),
    "o077": ("OBJECT", "Armored Van"),
    "o078": ("OBJECT", "Car Red"),
    "o089": ("OBJECT", "Book"),
    "o091": ("OBJECT", "Armor Helmet"),
    "o092": ("OBJECT", "Armor Torso"),
    "o093": ("OBJECT", "Armor Arm A"),
    "o094": ("OBJECT", "Armor Arm B"),
    "o095": ("OBJECT", "Armor Leg A"),
    "o096": ("OBJECT", "Armor Leg B"),
    "o147": ("OBJECT", "Car Teal"),
    "o148": ("OBJECT", "Car Brown 2"),
    "o150": ("OBJECT", "Acoustic Guitar"),
    "o151": ("OBJECT", "Bass Guitar"),
    "o152": ("OBJECT", "Violin"),
    "o153": ("OBJECT", "Violin Bow"),
    "o154": ("OBJECT", "Saxophone"),
    "o155": ("OBJECT", "Flute"),
    "o156": ("OBJECT", "Electric Guitar"),
    "o196": ("OBJECT", "Hover Car Orange"),
    "o198": ("OBJECT", "Hover Car Teal"),
    "o199": ("OBJECT", "Ornate Chest"),
    "o202": ("OBJECT", "Crystal Rock"),
    "o203": ("OBJECT", "Crystal Rock 2"),
    "o204": ("OBJECT", "Mat"),
    "o208": ("OBJECT", "Magazine"),
    "o209": ("OBJECT", "Magazine Stack"),
    "o211": ("OBJECT", "Dolphin"),
    "o212": ("OBJECT", "Anglerfish"),
    "o217": ("OBJECT", "Fish Skeleton"),
    "o228": ("OBJECT", "Machine Platform Red"),
    # named by hand
    "o005": ("OBJECT", "SeeD Personal Carrier Vehicle"),
    "7ed64f": ("OBJECT", "Car Blue"),
    "627ddf": ("OBJECT", "Car Yellow"),
    "d85ac7": ("BOSS_FIELD", "Propagator"),
    "ed5cd3": ("NPC", "Chocobo"),
    "fb8acc": ("NPC", "Chocobo"),
    "73f79e": ("NPC", "_flat_blue"),
}


def field_model_folder(code, hashid):
    """(top folder, folder name or None) of a non-main field model: code is its archive
    name (p020, o147, n005) or None, hashid the start of its hash."""
    if hashid in FIELD_NAMED:
        return FIELD_NAMED[hashid]
    if code in FIELD_NAMED:
        return FIELD_NAMED[code]
    if code in FIELD_BOSSES:
        return "BOSS_FIELD", FIELD_BOSSES[code]
    if code and code[0] == "o":
        return "OBJECT", None
    if code and code[0] == "n":
        return "BOSS_FIELD", None
    return "NPC", None
