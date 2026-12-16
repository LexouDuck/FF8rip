"""
`ff8rip.py --sample`: pack a small, representative part of a disc into one zip, so the
ripper can be developed and debugged without uploading a whole disc image.

The zip holds:
  info.json         the disc's file list, where FF8DISCn.IMG starts, the root, battle,
                    field and world map file tables, and the first bytes of every file
                    they list
  exe/<name>        the boot executable and SYSTEM.CNF
  img/<lba>.bin     runs of IMG sectors:
                      - the IMG's header and the small root files (overlays)
                      - every battle model file: monsters, party, weapons, summons/magic,
                        plus an even spread of the battle stages and magic overlays
                      - every field character model (main_chr .mch) and an even spread of
                        the field maps' scripts and character archives
                      - the world map's smaller files and the start of its terrain
"""
import json
import os
import struct
import time
import zipfile

from ff8img import SECTOR, MissingData, section_header
from psx import looks_like_lzs

MB = 1 << 20
HEAD_BYTES = 256
STAGES = 32          # battle stages to take (of ~160)
OVERLAYS = 12        # magic overlays (code) to take (of ~340)
FIELDS = 40          # field maps whose models to take (of ~300 per disc)
FIELD_MIMS = 4       # ... and of those, how many with their background image
FILE_MAX = 3 * MB // 2


class Progress:
    """Prints a status line at most a few times a second."""

    def __init__(self, log):
        self.log, self.t = log, 0.0

    def __call__(self, msg):
        if self.log and time.time() - self.t > 0.5:
            self.t = time.time()
            self.log(f"\r  {msg}" + " " * 10, end="")

    def done(self, msg):
        if self.log:
            self.log(f"\r  {msg}" + " " * 30)


def signature(data):
    n = section_header(data)
    if n is not None:
        return f"sec{n:02d}"
    if len(data) >= 8 and data[:4] == b"\x10\0\0\0" and data[4] in (0, 1, 2, 3, 8, 9) and data[5:8] == b"\0\0\0":
        return "tim"
    if data[:4] == b"AKAO":
        return "akao"
    return "other"


def is_mch(head):
    """Field character model: TIM offsets, 0xFFFFFFFF, model offset."""
    if len(head) < 16:
        return False
    w = struct.unpack_from(f"<{min(len(head), 64) // 4}I", head, 0)
    if 0xFFFFFFFF not in w[:12]:
        return False
    k = w.index(0xFFFFFFFF)
    # the TIM offsets carry flags in their top byte
    return k >= 1 and all(0 < x & 0xFFFFFF < 1 << 20 for x in w[:k]) and k + 1 < len(w) and 0 < w[k + 1] < 1 << 21


def even(items, n):
    """n items spread evenly over the list (all of them if there are fewer)."""
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def make_sample(img, extra, out_path, log=print, wanted=()):
    """wanted: output folder names of field models (e.g. model_2dc674, p020_ab12cd) whose
    character archives must be in the sample; "summons" adds the magic overlays that hold
    summoned creatures; "world" adds the whole world map terrain."""
    prog = Progress(log)
    disc = extra.get("disc")
    files = extra.get("files", {})
    info = dict(version=2, img_name=img.label, img_lba=img.img_lba, img_size=img.size, disc=img.disc,
                pal=img.pal, toc_offset=img.toc_offset,
                iso_files={k: list(v) for k, v in sorted(files.items())},
                root=[list(e) for e in img.root])
    picked = {}       # lba -> (size, reason)

    def pick(lba, size, why):
        if size > 0 and (lba not in picked or picked[lba][0] < size):
            picked[lba] = (size, why)

    # ---- boot executable
    exe_blobs = {}
    if disc is not None:
        cnf = files.get("SYSTEM.CNF")
        exe_name = None
        if cnf:
            data = disc.read_sectors(cnf[0], (cnf[1] + SECTOR - 1) // SECTOR)[:cnf[1]]
            exe_blobs["SYSTEM.CNF"] = data
            for line in data.decode("ascii", "replace").splitlines():
                if line.strip().upper().startswith("BOOT"):
                    exe_name = line.split("\\")[-1].split(":")[-1].split(";")[0].strip().upper()
        if not exe_name or exe_name not in files:
            exe_name = next((n for n in files if n[:4] in ("SLUS", "SLES", "SLPS", "SLPM", "SCES", "SCUS")), None)
        if exe_name:
            lba, size = files[exe_name]
            exe_blobs[exe_name] = disc.read_sectors(lba, (size + SECTOR - 1) // SECTOR)[:size]
        info["exe"] = exe_name
    log(f"  {img.label}: disc {img.disc}, {'PAL' if img.pal else 'NTSC'} layout, "
        f"IMG at sector {img.img_lba}, {len(img.root)} root files")

    # ---- tables
    prog("finding the battle file table")
    battle = img.battle_table()
    prog("finding the field file table")
    field = img.field_table()
    world = img.world_table()
    info["battle_table"] = battle
    info["field_table"] = [list(e) for e in field]
    info["world_table"] = [list(e) for e in world]
    log(f"\r  tables: {len(battle['entries']) if battle else 'NO'} battle files, {len(field)} field files, "
        f"{len(world)} world map files" + " " * 10)

    # ---- the first bytes of every listed file
    allfiles = set(map(tuple, img.root)) | set(field) | set(world)
    if battle:
        allfiles |= {tuple(e) for e in battle["entries"] if e[1]}
    heads = {}
    for k, (lba, size) in enumerate(sorted(allfiles)):
        try:
            heads[lba] = img.read(lba, min(size, HEAD_BYTES))
        except MissingData:
            pass
        prog(f"reading file headers: {k + 1}/{len(allfiles)}")
    info["heads"] = {str(k): dict(size=dict(allfiles)[k], sig=signature(h), head=h.hex()) for k, h in heads.items()}

    # ---- the IMG's own header and the small root files
    pick(img.img_lba, 8 * SECTOR, "img header")
    for i, (lba, size) in enumerate(img.root):
        h = heads.get(lba, b"")
        if size <= MB and (i < 30 or i >= 128 or (battle and i == battle["root"])) and h[:4] != b"AKAO":
            pick(lba, size, f"root {i}")

    # ---- battle: everything but most of the stages and the overlays
    if battle:
        ents = battle["entries"]
        first_mon = next((i for i, (l, s) in enumerate(ents) if s and signature(heads.get(l, b"")) == "sec11"), 0)
        stages, overlays = [], []
        for i, (lba, size) in enumerate(ents):
            if not size or size > FILE_MAX:
                continue
            lzs = looks_like_lzs(heads.get(lba, b""), size)
            if lzs and i < first_mon:
                stages.append((i, lba, size))
            elif lzs and i > first_mon + 200:
                overlays.append((i, lba, size))
            else:
                pick(lba, size, f"battle {i}")
        for i, lba, size in even(stages, STAGES):
            pick(lba, size, f"battle {i} stage")
        for i, lba, size in even(overlays, OVERLAYS):
            pick(lba, size, f"battle {i} overlay")

    # ---- field: all main character models, an even spread of maps
    n_mch = 0
    while n_mch < len(field) and (field[n_mch][1] < 64 or is_mch(heads.get(field[n_mch][0], b""))):
        n_mch += 1
    for i, (lba, size) in enumerate(field[:n_mch]):
        pick(lba, size, f"field {i} mch")
    triples = [(i, field[i:i + 3]) for i in range(n_mch, len(field) - 2, 3)]
    chosen = even(triples, FIELDS)
    with_mim = {t[0] for t in even(chosen, FIELD_MIMS)}
    for i, tri in chosen:
        for k, (lba, size) in enumerate(tri):
            if size <= FILE_MAX and (k > 0 or i in with_mim):
                pick(lba, size, f"field {i + k}")

    # ---- world map: the small files, the start of the big ones
    for i, (lba, size) in enumerate(world):
        pick(lba, size if "world" in wanted else min(size, 2 * MB), f"world {i}")

    # ---- asked-for field models: the archives they come from
    keys = [w.lower() for w in wanted if w not in ("summons", "world")]
    if keys:
        import names
        import rip_field
        import re

        def safe(x):        # as ff8rip.safe: the folder name
            x = re.sub(r"\s+-\s+", "-", x)
            return re.sub(r"[^\w\-]+", "_", x).strip("_") or "unnamed"
        mains, npcs = rip_field.collect([img], lambda *a, **k: None)
        found = set()
        for key, c in list(mains.items()) + list(npcs.items()):
            code = key.split("@")[0]
            label = names.field_main_name(code) if key in mains else (c.name or "model")
            hashed = key.split("@")[-1][:6] if key in mains else key[:6]
            for want in keys:
                if want in (safe(label).lower(), code) or want.endswith("_" + hashed):
                    found.add(want)
                    for _disc, k in c.places:
                        pick(*field[k], f"field {k} for {want}")
                        pick(*field[k - 1], f"field {k - 1} (script) for {want}")
                    if key in mains:
                        pick(*field[int(code[1:])], f"field {code}.mch for {want}")
        missing = [w for w in keys if w not in found]
        log(f"  asked-for models: {len(found)} found" + (f"; not on this disc: {', '.join(missing)}" if missing else ""))

    # ---- magic overlays holding summoned creatures
    if "summons" in wanted and battle:
        import names
        # and those of the GFs whose summons aren't ripped yet (Leviathan, Ifrit, Bahamut,
        # Cerberus, Alexander, the Brothers, Eden), to work on their format
        for eid in sorted(set(names.SUMMONS) | {6, 201, 202, 203, 204, 205, 206}):
            i = names.MAG_OVL_BASE + eid
            if i < len(battle["entries"]) and battle["entries"][i][1]:
                pick(*battle["entries"][i], f"battle {i} summon overlay")

    total = sum(s for s, _w in picked.values())
    info["picked"] = {str(k): v for k, v in sorted(picked.items())}

    # ---- merge into sector runs and write
    runs = []
    for lba, (size, _w) in sorted(picked.items()):
        end = lba + (size + SECTOR - 1) // SECTOR
        if runs and lba <= runs[-1][1]:
            runs[-1][1] = max(runs[-1][1], end)
        else:
            runs.append([lba, end])
    tmp_path = out_path + ".part"
    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_LZMA) as z:
        z.writestr("info.json", json.dumps(info, separators=(",", ":"), default=int))
        for name, blob in exe_blobs.items():
            z.writestr(f"exe/{name}", blob)
        for k, (a, b) in enumerate(runs):
            z.writestr(f"img/{a}.bin", img.src.read_sectors(a, b - a))
            prog(f"writing {out_path}: {100 * k // len(runs)}%")
    os.replace(tmp_path, out_path)
    prog.done(f"wrote {out_path} ({os.path.getsize(out_path) / MB:.1f} MB; "
              f"{total / MB:.1f} MB of game data in {len(runs)} runs)")
