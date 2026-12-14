"""
FF8DISCn.IMG access.

The PS1 version of FF8 has no file system to speak of: the disc holds SYSTEM.CNF, the boot
executable and one huge FF8DISCn.IMG, and the game reads everything by absolute disc
sector (LBA) from tables:

- the root table: 8-byte (LBA, size) entries at the start of the IMG (offset 0 on NTSC
  discs, 0x2800 on PAL ones; the game loads it from a sector hard-coded in the EXE)
- further tables inside files (the field list inside root file 2, the battle file list,
  ...), same 8-byte format.

So we keep the LBA where the IMG begins and read through it. The bytes can come from a
disc image (.bin/.cue/.iso, read in place), from an extracted FF8DISCn.IMG, or from a
sample zip made with `ff8rip.py --sample` (only some sectors present).
"""
import json
import os
import re
import struct
import zipfile

import numpy as np

from psx import looks_like_lzs, lzs_decompress

SECTOR = 2048


class MissingData(Exception):
    """Sectors that aren't in a sample zip."""


# --------------------------------------------------------------------------- sources

class DiscSource:
    """An IMG read in place from a disc image."""

    def __init__(self, disc, img_name, lba, size):
        self.disc, self.img_lba, self.size = disc, lba, size
        self.label = img_name

    def read_sectors(self, lba, n):
        return self.disc.read_sectors(lba, n)

    def close(self):
        self.disc.close()


class ImgFileSource:
    """An extracted FF8DISCn.IMG; img_lba is guessed by FF8Img if not known."""

    def __init__(self, path, img_lba=None):
        self.f = open(path, "rb")
        self.size = os.path.getsize(path)
        self.img_lba = img_lba
        self.label = os.path.basename(path)

    def read_sectors(self, lba, n):
        self.f.seek((lba - self.img_lba) * SECTOR)
        return self.f.read(n * SECTOR)

    def close(self):
        self.f.close()


class SampleSource:
    """A sample zip: info.json + img/<lba>.bin sector runs."""

    def __init__(self, path):
        self.z = zipfile.ZipFile(path)
        self.info = json.loads(self.z.read("info.json"))
        self.img_lba = self.info["img_lba"]
        self.size = self.info["img_size"]
        self.label = f"{os.path.basename(path)} ({self.info['img_name']})"
        self.runs = []
        for n in self.z.namelist():
            m = re.match(r"img/(\d+)\.bin$", n)
            if m:
                lba = int(m.group(1))
                self.runs.append((lba, lba + (self.z.getinfo(n).file_size + SECTOR - 1) // SECTOR, n))
        self.runs.sort()
        self._cache = {}

    def _run(self, name):
        if name not in self._cache:
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[name] = self.z.read(name)
        return self._cache[name]

    def read_sectors(self, lba, n):
        out = bytearray()
        cur, end = lba, lba + n
        while cur < end:
            hit = None
            for a, b, name in self.runs:
                if a <= cur < b:
                    hit = (a, b, name)
                    break
            if hit is None:
                raise MissingData(f"sector {cur} isn't in the sample")
            a, b, name = hit
            take = min(end, b) - cur
            out += self._run(name)[(cur - a) * SECTOR:(cur - a + take) * SECTOR]
            cur += take
        return bytes(out)

    def has(self, lba, size):
        try:
            self.read_sectors(lba, (size + SECTOR - 1) // SECTOR)
            return True
        except MissingData:
            return False

    def head(self, lba):
        """The first bytes of a file the sample only indexed."""
        h = self.info.get("heads", {}).get(str(lba))
        return bytes.fromhex(h["head"]) if h else None

    def extra(self, name):
        return self.z.read(name)

    def close(self):
        self.z.close()


# --------------------------------------------------------------------------- IMG

class FF8Img:
    def __init__(self, source, disc=None):
        self.src = source
        self.size = source.size
        self.nsect = (self.size + SECTOR - 1) // SECTOR
        self.label = source.label
        self.disc = disc
        if disc is None:
            m = re.search(r"DISC(\d)", source.label.upper())
            self.disc = int(m.group(1)) if m else None
        self.toc_offset = 0
        if source.img_lba is None:
            source.img_lba = self._guess_lba()
        self.img_lba = source.img_lba
        self.root = self._read_root()
        self._cache = {}

    def close(self):
        self.src.close()

    # ---------------------------------------------------------------- raw access

    def valid(self, lba, size):
        s = lba - self.img_lba
        return 0 < size < 64 << 20 and 0 <= s < self.nsect and s * SECTOR + size <= self.size + SECTOR

    def read(self, lba, size):
        """size bytes from absolute disc sector lba."""
        s = lba - self.img_lba
        if s < 0 or s >= self.nsect:
            raise ValueError(f"sector {lba} is outside {self.label}")
        n = (size + SECTOR - 1) // SECTOR
        try:
            return self.src.read_sectors(lba, n)[:size]
        except MissingData:
            head = self.src.head(lba) if hasattr(self.src, "head") else None
            if head is not None and size <= len(head):
                return head[:size]
            raise

    def read_head(self, offset, size):
        """Bytes at an offset from the start of the IMG."""
        s, o = divmod(offset, SECTOR)
        return self.src.read_sectors(self.src.img_lba + s, (o + size + SECTOR - 1) // SECTOR)[o:o + size]

    def read_lzs(self, lba, size):
        csize = struct.unpack("<I", self.read(lba, 4))[0]
        if csize > size + SECTOR or csize + 4 + SECTOR < size:
            raise ValueError(f"sector {lba}: not LZS (size word {csize}, entry {size})")
        return lzs_decompress(self.read(lba, csize + 4))

    # ---------------------------------------------------------------- tables

    def entries(self, data, offset, limit=None, gaps=False):
        """(lba, size) pairs from offset until one is invalid. With gaps, entries of size 0
        (files missing from this disc) are kept as (lba, 0)."""
        out = []
        p = offset
        while p + 8 <= len(data) and (limit is None or len(out) < limit):
            lba, size = struct.unpack_from("<II", data, p)
            if not self.valid(lba, size) and not (gaps and size == 0 and self.valid(lba, 1)):
                break
            out.append((lba, size))
            p += 8
        while gaps and out and out[-1][1] == 0:
            out.pop()
        return out

    def _guess_lba(self):
        """Raw IMG given without its disc: infer the LBA it starts at from the root table,
        whose lowest entry is the file right after the table's sector."""
        for toc in (0, 0x2800):
            self.src.f.seek(toc)
            head = self.src.f.read(64 * 8)
            lbas = [struct.unpack_from("<I", head, p)[0] for p in range(0, 64 * 8, 8)]
            sizes = [struct.unpack_from("<I", head, p + 4)[0] for p in range(0, 64 * 8, 8)]
            if all(0 < s < 64 << 20 for s in sizes[:16]):
                return min(lbas) - (toc // SECTOR + 1)
        raise ValueError(f"{self.label}: can't find FF8's root file table")

    def _read_root(self):
        for toc in (0, 0x2800):
            root = self.entries(self.read_head(toc, SECTOR), 0)
            if len(root) >= 16:
                self.toc_offset = toc
                return root
        raise ValueError(f"{self.label}: no FF8 root file table found")

    @property
    def pal(self):
        return self.toc_offset == 0x2800

    def root_file(self, i, lzs=False):
        lba, size = self.root[i]
        return self.read_lzs(lba, size) if lzs else self.read(lba, size)

    def scan_tables(self, data, min_len=8):
        """Every run of >= min_len valid, mostly non-overlapping (lba, size) entries at a
        4-byte aligned offset in data: list of (offset, entries)."""
        out = []
        n = len(data) // 4
        if n < 2 * min_len:
            return out
        w = np.frombuffer(data, np.uint32, n).astype(np.int64)
        base = self.img_lba
        for par in (0, 1):
            lba = w[par:n - 1:2]
            size = w[par + 1:n:2]
            m = len(size)
            lba = lba[:m]
            rel = lba - base
            ok = (size > 0) & (size < 64 << 20) & (rel >= 0) & (rel < self.nsect) & \
                 (rel * SECTOR + size <= self.size + SECTOR)
            # runs of consecutive ok pairs
            i = 0
            idx = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]])))
            for a, b in zip(idx[0::2], idx[1::2]):
                if b - a < min_len:
                    continue
                ents = list(zip(lba[a:b].tolist(), size[a:b].tolist()))
                if not plausible_table(ents):
                    continue
                out.append(((par + 2 * a) * 4, ents))
                i += 1
        out.sort()
        return out

    def battle_table(self):
        """The battle file list (in BATTLE.OVL, a root file): scene.out, then the stages,
        monsters, party bodies, weapons, magic/summon files and their overlays, in a fixed
        order. Entries of size 0 are files missing from this disc. Found as the table in a
        root file whose files are mostly FF8 battle model files (11 sections)."""
        if "battle" in self._cache:
            return self._cache["battle"]
        best = (0, None, None, [])
        for i, (lba, size) in enumerate(self.root):
            if size > 4 << 20:
                continue
            try:
                data = self.root_file(i)
            except MissingData:
                continue
            for off, run in self.scan_tables(data, min_len=100):
                # the run may have started after gaps; walk back over gap entries
                start = off
                while start >= 8:
                    lba0, size0 = struct.unpack_from("<II", data, start - 8)
                    if size0 == 0 and self.valid(lba0, 1) or self.valid(lba0, size0):
                        start -= 8
                    else:
                        break
                ents = self.entries(data, start, gaps=True)
                score = 0
                for lba, size in ents[:400]:
                    if size >= 64:
                        try:
                            if section_header(self.read(lba, 64)) == 11:
                                score += 1
                        except MissingData:
                            pass
                if score > best[0]:
                    best = (score, i, start, ents)
        out = dict(root=best[1], offset=best[2], entries=best[3]) if best[0] >= 20 else None
        self._cache["battle"] = out
        return out

    def world_table(self):
        """The world map file list (in WORLD.OVL, an LZS root file): wmx.obj (terrain,
        ~30 MB, first), the other world map files after it."""
        if "world" in self._cache:
            return self._cache["world"]
        out = []
        for i, (lba, size) in enumerate(self.root):
            try:
                if size > 1 << 20 or not looks_like_lzs(self.read(lba, 8), size):
                    continue
                data = self.root_file(i, lzs=True)
            except (MissingData, ValueError):
                continue
            for off, run in self.scan_tables(data, min_len=8):
                if run[0][1] > 16 << 20 and run[0][1] == max(s for _l, s in run):
                    out = run
            if out:
                break
        self._cache["world"] = out
        return out

    def field_table(self):
        """Field file list (root file 2 = FIELD.BIN, LZS): the entries follow a fixed bit of
        MIPS code (as found by Deling's FF8DiscArchive::fieldDirectory)."""
        if "field" in self._cache:
            return self._cache["field"]
        out = []
        try:
            data = self.root_file(2, lzs=True)
        except (ValueError, MissingData, struct.error):
            data = b""
        pat = bytes.fromhex("040005241800bf8f1400b18f1000b08f2000bd270800e00300000000")
        i = data.find(pat)
        if i >= 0:
            p = i + len(pat)
            end = data.find(bytes.fromhex("0000010002000300"), p)
            n = (end - p) // 8 if end > 0 and (end - p) % 8 == 0 else None
            out = self.entries(data, p, limit=n)
        self._cache["field"] = out
        return out


def plausible_table(ents):
    """Real FF8 file tables point at distinct, non-overlapping files."""
    if len({e[0] for e in ents}) < 0.9 * len(ents):
        return False
    s = sorted(ents)
    bad = sum(1 for (a, sa), (b, _sb) in zip(s, s[1:]) if a + (sa + SECTOR - 1) // SECTOR > b)
    return bad <= 0.1 * len(ents)


def section_header(data):
    """Section count if data starts like FF8's sectioned files (battle .dat, ...): u32 n,
    then n non-decreasing u32 offsets, the first just past the header. Else None."""
    if len(data) < 12:
        return None
    n = struct.unpack_from("<I", data, 0)[0]
    if not 1 <= n <= 64 or len(data) < 4 + 4 * n:
        return None
    offs = struct.unpack_from(f"<{n}I", data, 4)
    if offs[0] not in (4 + 4 * n, 8 + 4 * n):
        return None
    if any(b < a for a, b in zip(offs, offs[1:])):
        return None
    if offs[-1] > 8 << 20:
        return None
    return n


# --------------------------------------------------------------------------- opening

def open_input(path, tmpdir, log=print):
    """FF8Img for a disc image (.cue/.bin/.iso/.bin.ecm), an extracted FF8DISCn.IMG, or a
    sample zip. Returns (img, extra) where extra has the disc's other files' info."""
    import ecm
    from discimage import DiscImage, bin_from_cue
    if zipfile.is_zipfile(path):
        src = SampleSource(path)
        return FF8Img(src), dict(sample=src.info)
    src = path
    if path.lower().endswith(".cue"):
        src = bin_from_cue(path)
        if not os.path.exists(src) and os.path.exists(src + ".ecm"):
            src += ".ecm"
        elif not os.path.exists(src):
            raise SystemExit(f"{path} refers to {os.path.basename(src)}, which doesn't exist next to it")
    if ecm.is_ecm(src):
        decoded = os.path.join(tmpdir, re.sub(r"[^\w.-]+", "_", os.path.basename(src)) + ".bin")
        name = os.path.basename(src)

        def progress(done, total):
            print(f"\r  decoding {name}: {100 * done // max(total, 1)}%", end="", flush=True)

        try:
            ecm.decode(src, decoded, progress=progress)
        except ecm.ECMError as e:
            raise SystemExit(f"\n{e}")
        print(f"\r  decoding {name}: done, checksum OK", flush=True)
        src = decoded
    with open(src, "rb") as f:
        head = f.read(16)
    if not head.startswith(b"\x00\xff\xff\xff") and src.upper().endswith(".IMG"):
        return FF8Img(ImgFileSource(src)), {}
    disc = DiscImage(src)
    files = disc.files()
    img = next((n for n in sorted(files) if re.match(r"FF8(DISC\d|TRY)\.IMG$", n)), None)
    if img is None:
        raise SystemExit(f"{path}: no FF8DISCn.IMG on this disc - is it Final Fantasy VIII?")
    lba, size = files[img]
    m = re.match(r"FF8DISC(\d)", img)
    return FF8Img(DiscSource(disc, img, lba, size), disc=int(m.group(1)) if m else None), \
        dict(disc=disc, files=files)
