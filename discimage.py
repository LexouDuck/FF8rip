"""
Pull FF8DISCn.IMG out of a PlayStation disc image (.bin/.cue raw 2352-byte sectors, or a
2048-byte .iso; .bin.ecm files are decoded first by ecm.py) by reading the ISO9660 file
system. No external tools needed.

FF8 addresses everything inside the IMG by absolute disc sector (LBA), so besides the
IMG's bytes we keep the LBA it starts at.
"""
import os
import re
import struct

import numpy as np

SYNC = b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00"


def bin_from_cue(cue):
    with open(cue, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r'\s*FILE\s+"?(.+?)"?\s+BINARY', line, re.I)
            if m:
                return os.path.join(os.path.dirname(cue), m.group(1))
    raise ValueError(f"{cue}: no BINARY FILE entry")


class DiscImage:
    def __init__(self, path):
        if path.lower().endswith(".cue"):
            path = bin_from_cue(path)
        self.path = path
        self.f = open(path, "rb")
        head = self.f.read(16)
        size = os.path.getsize(path)
        if head[:12] == SYNC and size % 2352 == 0:
            self.sector_size, self.data_offset = 2352, 24     # Mode 2 Form 1 (PS1)
            self.f.seek(15)
            if self.f.read(1) == b"\x01":
                self.data_offset = 16                          # Mode 1
        elif head[:12] == SYNC:
            # some rips are truncated or padded by a few bytes; sectors are still 2352
            self.sector_size, self.data_offset = 2352, 24
        elif size % 2048 == 0:
            self.sector_size, self.data_offset = 2048, 0
        else:
            raise ValueError(f"{path}: unrecognised disc image (supported: .cue, .bin, .iso, .bin.ecm, "
                             f"FF8DISCn.IMG; convert .chd/.pbp to .bin/.cue first)")

    def read_sectors(self, lba, count):
        """count 2048-byte user-data sectors starting at lba (short at the end of the disc)."""
        if self.sector_size == 2048:
            self.f.seek(lba * 2048)
            return self.f.read(count * 2048)
        self.f.seek(lba * 2352)
        raw = self.f.read(count * 2352)
        n = len(raw) // 2352
        if n == 0:
            return b""
        arr = np.frombuffer(raw, np.uint8, n * 2352).reshape(n, 2352)
        return arr[:, self.data_offset:self.data_offset + 2048].tobytes()

    def _dir_records(self, lba, size):
        data = self.read_sectors(lba, (size + 2047) // 2048)
        p = 0
        while p < len(data):
            n = data[p]
            if n == 0:
                p = (p // 2048 + 1) * 2048
                continue
            rec = data[p:p + n]
            ext_lba = struct.unpack_from("<I", rec, 2)[0]
            ext_len = struct.unpack_from("<I", rec, 10)[0]
            flags = rec[25]
            name = rec[33:33 + rec[32]].decode("ascii", "replace").split(";")[0]
            yield name, ext_lba, ext_len, bool(flags & 2)
            p += n

    def files(self):
        """Every file on the disc: name -> (lba, size)."""
        pvd = self.read_sectors(16, 1)
        if pvd[1:6] != b"CD001":
            raise ValueError(f"{self.path}: no ISO9660 volume descriptor")
        root = pvd[156:156 + 34]
        lba, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
        stack = [(lba, size)]
        seen = set()
        out = {}
        while stack:
            lba, size = stack.pop()
            if lba in seen:
                continue
            seen.add(lba)
            for name, l, s, is_dir in self._dir_records(lba, size):
                if name in ("\x00", "\x01", ""):
                    continue
                if is_dir:
                    stack.append((l, s))
                else:
                    out[name.upper()] = (l, s)
        return out

    def extract_range(self, lba, size, dest, progress=None):
        with open(dest, "wb") as out:
            remaining, i = size, 0
            chunk = 512
            while remaining > 0:
                n = min(chunk, (remaining + 2047) // 2048)
                data = self.read_sectors(lba + i, n)
                out.write(data[:remaining])
                remaining -= len(data)
                i += n
                if progress:
                    progress(size - max(remaining, 0), size)
        return dest

    def close(self):
        self.f.close()
