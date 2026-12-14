"""
`ff8rip.py --sample`: pack a small, representative part of a disc into one zip, so the
ripper can be developed and debugged without uploading a whole disc image.

The zip holds:
  info.json         the disc's file list, where FF8DISCn.IMG starts, every file table
                    found (where, and its (LBA, size) entries), the first bytes of every
                    file those tables list, and every sector that starts like a
                    "sectioned" file (battle .dat etc.)
  exe/<name>        the boot executable and SYSTEM.CNF
  img/<lba>.bin     runs of IMG sectors: the IMG's header, the small root files, all
                    battle monsters/characters/weapons and an even spread of everything
                    else that the tables list, up to a size budget per kind of file.
"""
import json
import os
import math
import struct
import time
import zipfile

import numpy as np

from ff8img import SECTOR, MissingData, section_header
from psx import looks_like_lzs, lzs_decompress

MB = 1 << 20
FILE_MAX = 3 * MB // 2          # skip single files bigger than this (movies, music, ...)
GROUP_BUDGET = 3 * MB           # per table and kind of file
SEC11_BUDGET = 24 * MB          # battle monsters (11 sections): take them all
FIELD_BUDGET = 8 * MB
TOTAL_BUDGET = 90 * MB
HEAD_BYTES = 256


class Progress:
    """Prints a status line at most a few times a second (one line per task)."""

    def __init__(self, log):
        self.log, self.t = log, 0.0

    def __call__(self, msg, force=False):
        if self.log and (force or time.time() - self.t > 0.5):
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


def spread(items, budget):
    """An even spread of (key, size) items whose sizes add up to at most budget."""
    total = sum(s for _k, s in items)
    if total <= budget:
        return list(items)
    k = math.ceil(total / budget)
    out, used = [], 0
    for it in items[::k]:
        if used + it[1] > budget:
            break
        out.append(it)
        used += it[1]
    return out


def scan_section_sectors(img, log):
    """Every IMG sector that starts like a sectioned file: list of (lba, n, offsets...)."""
    found = []
    prog = Progress(log)
    chunk = 4096
    t0 = time.time()
    for s0 in range(0, img.nsect, chunk):
        n = min(chunk, img.nsect - s0)
        try:
            raw = img.src.read_sectors(img.img_lba + s0, n)
        except MissingData:
            continue
        n = len(raw) // SECTOR
        if n == 0:
            break
        w = np.frombuffer(raw, np.uint32, n * SECTOR // 4).reshape(n, SECTOR // 4)[:, :20].astype(np.int64)
        cnt = w[:, 0]
        cand = np.flatnonzero((cnt >= 1) & (cnt <= 18) & ((w[:, 1] == 4 + 4 * cnt) | (w[:, 1] == 8 + 4 * cnt)))
        for i in cand:
            hdr = raw[i * SECTOR:i * SECTOR + 4 + 4 * 19]
            c = section_header(hdr)
            if c is not None:
                offs = list(struct.unpack_from(f"<{min(c, 18) + 1}I", hdr, 0))
                found.append([img.img_lba + s0 + int(i)] + offs)
        prog(f"scanning sectors: {100 * s0 // img.nsect}%")
    prog.done(f"scanned {img.nsect} sectors: {len(found)} sectioned files ({time.time() - t0:.0f}s)")
    return found


def make_sample(img, extra, out_path, log=print):
    disc = extra.get("disc")
    files = extra.get("files", {})
    info = dict(version=1, img_name=img.label, img_lba=img.img_lba, img_size=img.size, disc=img.disc,
                pal=img.pal, toc_offset=img.toc_offset,
                iso_files={k: list(v) for k, v in sorted(files.items())},
                root=[list(e) for e in img.root])
    prog = Progress(log)
    picked = {}       # lba -> (size, reason)

    def pick(lba, size, why):
        if lba not in picked or picked[lba][0] < size:
            picked[lba] = (size, why)

    def picked_bytes():
        return sum(s for s, _w in picked.values())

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

    # ---- the IMG's own header and the small root files
    pick(img.img_lba, 8 * SECTOR, "img header")
    for i, (lba, size) in enumerate(img.root):
        if size <= 2 * MB:
            pick(lba, size, f"root {i}")

    # ---- file tables, in the EXE, root files (raw and decompressed) and the files they list
    tables, seen = [], set()

    def add_tables(where, data):
        for off, ents in img.scan_tables(data):
            key = tuple(ents)
            if key in seen:
                continue
            seen.add(key)
            tables.append(dict(source=where, offset=off, entries=[list(e) for e in ents]))

    for name, blob in exe_blobs.items():
        add_tables(f"exe:{name}", blob)
    for i, (lba, size) in enumerate(img.root):
        if size > 8 * MB:
            continue
        data = img.read(lba, size)
        add_tables(f"root:{i}", data)
        if looks_like_lzs(data, size):
            try:
                dec = lzs_decompress(data)
                add_tables(f"root:{i}:lzs", dec)
            except Exception:
                pass
        prog(f"looking for file tables: root file {i + 1}/{len(img.root)}")
    first_level = list(tables)
    listed = sorted({(e[0], e[1]) for t in first_level for e in t["entries"]})
    for k, (lba, size) in enumerate(listed):
        if size <= MB:
            try:
                add_tables(f"file:{lba}", img.read(lba, size))
            except MissingData:
                pass
        prog(f"looking for file tables: listed file {k + 1}/{len(listed)}")
    prog.done(f"found {len(tables)} file tables")
    info["tables"] = tables
    field = img.field_table()
    info["field_table"] = [list(e) for e in field]

    # ---- the first bytes of every listed file
    allfiles = sorted({(e[0], e[1]) for t in tables for e in t["entries"]} | set(map(tuple, field)))
    heads = {}
    for k, (lba, size) in enumerate(allfiles):
        try:
            h = img.read(lba, min(size, HEAD_BYTES))
        except MissingData:
            continue
        heads[lba] = dict(size=size, sig=signature(h), head=h.hex())
        prog(f"reading file headers: {k + 1}/{len(allfiles)}")
    prog.done(f"read the headers of {len(heads)} files")
    info["heads"] = {str(k): v for k, v in heads.items()}

    # ---- sectioned files anywhere in the IMG (in case some table wasn't found)
    info["sectioned"] = scan_section_sectors(img, log)

    # ---- pick files: per table, per kind, an even spread within a budget
    sec11_from_tables = 0
    for t in sorted(tables, key=lambda t: -len(t["entries"])):
        groups = {}
        for lba, size in t["entries"]:
            if size > FILE_MAX or lba not in heads:
                continue
            groups.setdefault(heads[lba]["sig"], []).append((lba, size))
        for sig, items in groups.items():
            if sig == "akao":
                continue                       # sound
            budget = SEC11_BUDGET if sig == "sec11" else GROUP_BUDGET
            if sig == "sec11":
                sec11_from_tables += len(items)
            for lba, size in spread(items, budget):
                pick(lba, size, f"table {t['source']}@{t['offset']} {sig}")
    if field:
        items = [(lba, size) for lba, size in field if size <= FILE_MAX]
        for lba, size in spread(items, FIELD_BUDGET):
            pick(lba, size, "field")
    if sec11_from_tables < 50:
        # no battle table found: take the sector-scan hits with 11 sections
        hits = sorted(h for h in info["sectioned"] if h[1] == 11)
        all_starts = sorted(h[0] for h in info["sectioned"])
        items = []
        for h in hits:
            nxt = next((s for s in all_starts if s > h[0]), h[0] + 256)
            items.append((h[0], min((nxt - h[0]) * SECTOR, FILE_MAX)))
        for lba, size in spread(items, SEC11_BUDGET):
            pick(lba, size, "scan sec11")

    # ---- trim to the total budget (root files and header first, then smaller groups)
    order = sorted(picked.items(), key=lambda kv: (not kv[1][1].startswith(("img", "root")), kv[0]))
    kept, total = {}, 0
    for lba, (size, why) in order:
        if total + size > TOTAL_BUDGET and not why.startswith(("img", "root")):
            continue
        kept[lba] = (size, why)
        total += size
    info["picked"] = {str(k): v for k, v in sorted(kept.items())}

    # ---- merge into sector runs and write
    runs = []
    for lba, (size, _w) in sorted(kept.items()):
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
