"""
Battle models: monsters, party members (body + their first weapon) and weapons.
"""
import hashlib
import struct

import battle
import names
from ff8img import MissingData

MONSTER_FIRST, MONSTER_COUNT = 167, 144
READ_ERRORS = (battle.FormatError, struct.error, ValueError, IndexError, MissingData)


def _read(img, entries, i):
    if i >= len(entries) or entries[i][1] == 0:
        return None
    lba, size = entries[i]
    return img.read(lba, size)


def monsters(img, log):
    """Yield (code, name, BattleFile, raw bytes) for every monster file on this disc."""
    table = img.battle_table()
    if not table:
        log("  no battle file table found")
        return
    ents = table["entries"]
    for k in range(MONSTER_COUNT):
        code = f"c0m{k:03d}"
        try:
            data = _read(img, ents, MONSTER_FIRST + k)
            if data is None:
                continue
            bf = battle.BattleFile(data)
            if not bf.geom.polys:
                continue
        except READ_ERRORS as e:
            log(f"  {code}: skipped ({e})")
            continue
        yield code, bf.name or code, bf, data


def party(img, log):
    """Yield ('body'|'weapon', code, BattleFile, raw bytes) for every party file."""
    table = img.battle_table()
    if not table:
        return
    ents = table["entries"]
    for k, code in enumerate(names.CODES):
        try:
            data = _read(img, ents, names.PARTY_FIRST + k)
            if data is None:
                continue
            bf = battle.BattleFile(data)
        except READ_ERRORS as e:
            log(f"  {code}: skipped ({e})")
            continue
        yield ("body" if code[2] == "c" else "weapon"), code, bf, data


def digest(data):
    return hashlib.sha1(data).hexdigest()[:12]


STAGE_FIRST, STAGE_COUNT = 1, 163


def stages(img, log):
    """Yield (code, Stage, raw bytes) for every battle stage on this disc."""
    import stage
    table = img.battle_table()
    if not table:
        return
    ents = table["entries"]
    for k in range(STAGE_COUNT):
        code = f"a0stg{k:03d}"
        try:
            data = _read(img, ents, STAGE_FIRST + k)
            if data is None:
                continue
            st = stage.Stage(data)
        except READ_ERRORS + (stage.FormatError,) as e:
            log(f"  {code}: skipped ({e})")
            continue
        yield code, st, data
