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


def summons(img, log):
    """Yield (table index, file name, offset, BattleFile with textures, raw container
    bytes) for every summoned creature model on this disc."""
    import names
    import summon
    table = img.battle_table()
    if not table:
        return
    ents = table["entries"]
    files = {}

    def get(i):
        if i not in files:
            try:
                data = _read(img, ents, i)
                files[i] = summon.unpack(data) if data is not None else None
            except READ_ERRORS:
                files[i] = None
        return files[i]

    by_name = {}
    for i in range(names.MAG_FIRST, len(ents)):
        by_name.setdefault(names.mag_file(i), i)

    def get_file(name):
        return get(by_name[name]) if name in by_name else None

    groups = {}
    for i in range(names.MAG_FIRST, len(ents)):
        g = names.mag_group(names.mag_file(i))
        if g is not None and i <= names.MAG_OVL_BASE:
            groups.setdefault(g, []).append(i)
    for i in range(names.MAG_FIRST, len(ents)):
        fname = names.mag_file(i) or f"entry{i}"
        if not ents[i][1]:
            continue
        data = get(i)
        if data is None:
            continue
        offs = [0] if data[:8] == b"\x04\0\0\0\x18\0\0\0" else []
        if fname.endswith(".ovl") and not offs:
            offs = summon.containers(data)
        models = []
        spans = []
        for o in offs:
            try:
                bf = summon.load(data[o:])
            except READ_ERRORS:
                continue
            end = o + struct.unpack_from("<I", data, o + 4 + 4 * 4)[0]
            models.append((o, bf, end))
            spans.append((o, end))
        # the big GFs (Ifrit, Bahamut, Eden...): bare skeleton + geometry + animations
        for o, bf, end in summon.loose(data):
            if not any(a <= o < b for a, b in spans):
                models.append((o, bf, end))
        for k, (o, bf, end) in enumerate(models):
            try:
                raw = summon.raw_textures(fname, k, get_file)
            except ValueError as e:
                log(f"  {fname}: textures not found ({e})")
                raw = []
            if raw:
                bf.textures = battle.TextureSet(raw, match_clut=True)
                yield i, fname, o, bf, data[o:end]
                continue
            # candidate textures: TIMs in this file, then its group's files, then nearby files
            g = names.mag_group(fname)
            group = groups.get(g, [])
            if fname.endswith(".ovl"):
                # effect NNN's data files are named magNNN-1_x.yy (see names.summon_name)
                group = groups.get(g - 1, []) + group
            near = sorted((j for j in range(max(names.MAG_FIRST, i - 40), min(names.MAG_OVL_BASE + 1, i + 41))
                           if j not in group), key=lambda j: abs(j - i))
            cands = summon.tims_of(data)
            for j in sorted(group, key=lambda j: abs(j - i)) + near:
                if j != i and get(j) is not None:
                    cands += summon.tims_of(get(j))
            bf.textures = battle.TextureSet(cands, match_clut=True)
            yield i, fname, o, bf, data[o:end]
