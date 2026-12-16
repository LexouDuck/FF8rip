"""
Summoned creatures (Guardian Forces and the like) that are ordinary skinned battle models:
4-section containers (skeleton, geometry, animations, an empty trailer) laid out like the
first sections of a monster file. They are either a whole file of their magic group
(Quezacotl, Shiva, Siren, Pandemona, Doomtrain, Diablos, Odin, Gilgamesh...) or embedded
in the group's overlay code (magNNN.ovl: Angelo, Carbuncle, Phoenix, MiniMog...).

Their textures are TIMs elsewhere in the group (or in the overlay), uploaded to the VRAM
position in their header; several files of a group often share a VRAM area, so a face
takes the first candidate TIM that covers both its texture area and its palette row.

The GFs with a cinematic of their own (Leviathan, Ifrit, Bahamut, Cerberus, Alexander, the
Brothers, Eden) have the same sections with no container header around them: a skeleton,
the geometry right after it, then the animations (see loose()), inside their overlay or a
data file; their textures are headerless (see RAW_TEXTURES).
"""
import re
import struct

import battle
from psx import TIM, find_tims, looks_like_lzs, lzs_decompress


def containers(data):
    """Offsets of 4-section battle model containers in data (at 0, or embedded)."""
    out = []
    for o in range(0, len(data) - 32, 4):
        if data[o] != 4 or data[o + 1:o + 4] != b"\0\0\0" or struct.unpack_from("<I", data, o + 4)[0] != 24:
            continue
        try:
            bf = load(data[o:])
        except (battle.FormatError, struct.error, ValueError, IndexError):
            continue
        if len(bf.geom.polys) >= 8:
            out.append(o)
    return out


def loose(data, min_polys=8):
    """Battle models stored as bare sections, without a container header (the big GFs'
    summon overlays and data files): a skeleton (16 + 48 * bones bytes), the geometry
    right after it, then the animations. [(offset, BattleFile, end of geometry)]."""
    out = []
    n = len(data)
    after = 0
    for m in _SKELETON.finditer(data):
        o = m.start()
        if o & 3 or o < after:
            continue
        nb = data[o]
        g = o + 16 + 48 * nb
        if g + 8 > n:
            continue
        nobj = struct.unpack_from("<I", data, g)[0]
        if not 1 <= nobj <= 64 or struct.unpack_from("<I", data, g + 4)[0] != 4 + 4 * nobj:
            continue
        try:
            skel = battle.Skeleton(data[o:g])
            geom = battle.Geometry(data[g:])
        except (battle.FormatError, struct.error, ValueError, IndexError):
            continue
        if len(geom.polys) < min_polys or (len(geom.bones) and geom.bones.max() >= nb):
            continue
        gend = g + geom.end
        anims = []
        for a in range((gend + 3) & ~3, min(gend + 64, n - 8), 4):
            cnt, first = struct.unpack_from("<2I", data, a)
            if 1 <= cnt <= 512 and first == 4 + 4 * cnt:
                anims = battle.read_animations(data[a:], nb)
                break
        bf = battle.BattleFile.__new__(battle.BattleFile)
        bf.secs = [data[o:g], data[g:gend], b"", b""]
        bf.skel, bf.geom, bf.anims = skel, geom, anims
        bf.name = None
        bf.textures = battle.TextureSet([])
        out.append((o, bf, gend))
        after = gend
    return out


# bone count (u8, then 0), 14 bytes, then the root bone's parent 0xFFFF
_SKELETON = re.compile(rb"(?=[\x02-\xc8]\x00.{14}\xff\xff)", re.S)


def load(data):
    """BattleFile of a 4-section container (no textures yet)."""
    secs = battle.sections(data)
    if len(secs) != 4:
        raise battle.FormatError("not a 4-section container")
    s0 = secs[0]
    if not s0 or len(s0) != 16 + 48 * s0[0]:
        raise battle.FormatError("no skeleton")
    bf = battle.BattleFile.__new__(battle.BattleFile)
    bf.secs = secs
    bf.skel = battle.Skeleton(s0)
    bf.geom = battle.Geometry(secs[1])
    bf.anims = battle.read_animations(secs[2], bf.skel.count)
    bf.name = None
    bf.textures = battle.TextureSet([])
    return bf


def unpack(data):
    """Overlays are LZS-compressed; other magic files aren't."""
    if looks_like_lzs(data, len(data)):
        try:
            return lzs_decompress(data)
        except (IndexError, ValueError):
            pass
    return data


def tims_of(data):
    return [t for _o, t in find_tims(data)]


# --------------------------------------------------------------------------- raw textures

HALF = 128 * 128        # one 8bpp half texture page: 128 x 128 texels
_PAGES = (832, 768, 704)


def raw_tim(pixels, palette, half):
    """A TIM for half texture page `half` of the big GFs' VRAM area (half 0 = page 832
    top, 1 = its bottom, 2 = page 768 top...), with CLUT row 224 + half."""
    x, y = _PAGES[half // 2], 256 + 128 * (half % 2)
    clut = struct.pack("<IHHHH", 12 + 512, 320, 224 + half, 256, 1) + bytes(palette)
    image = struct.pack("<IHHHH", 12 + HALF, x, y, 64, 128) + bytes(pixels)
    return TIM(struct.pack("<II", 0x10, 9) + clut + image)


# The GFs with a cinematic summon (Leviathan, Ifrit, Bahamut, Cerberus, Alexander, the
# Brothers, Eden) keep their texture pages as headerless pixel data: half pages of 128 x 128
# 8bpp texels, in their data files (after the 0x1C header of the packed ones) or inside
# the overlay; their palettes are a block of 512-byte CLUT rows in the overlay. Nothing in
# the files says where (the overlay's code uploads them), so their places are listed here,
# found by matching the models' UV layouts against the data. A model's faces use half
# page h (h = 0: page 832 top, 1: its bottom, 2: page 768 top...) with CLUT row 224 + h.
#   model (file, n-th model in it): (palettes (file, offset), [half page (file, offset)...])
RAW_TEXTURES = {
    ("mag005_b.05", 0): (("mag006.ovl", 151964), [("mag005_b.03", 0), ("mag005_b.04", 0)]),
    ("mag201.ovl", 0): (("mag201.ovl", 200896), [("mag201.ovl", 275456), ("mag201.ovl", 291840)]),
    ("mag201_b.12", 0): (("mag202.ovl", 360816), [("mag201_b.04", 380), ("mag201_b.04", 16764),
                                                  ("mag201_b.05", 380), ("mag201_b.05", 16764)]),
    ("mag202.ovl", 0): (("mag202.ovl", 360816), [("mag201_b.04", 380), ("mag201_b.04", 16764),
                                                 ("mag201_b.05", 380), ("mag201_b.05", 16764)]),
    ("mag203.ovl", 0): (("mag203.ovl", 208976), [("mag202_b.03", 0), ("mag202_b.04", 208),
                                                 ("mag202_b.04", 16592)]),
    ("mag204.ovl", 0): (("mag204.ovl", 90824), [("mag203_b.05", 200), ("mag203_b.05", 16584),
                                                ("mag203_b.06", 200), ("mag203_b.06", 16584)]),
    ("mag204_b.03", 0): (("mag205.ovl", 273964), [("mag205.ovl", 222252), ("mag205.ovl", 238636),
                                                  ("mag205.ovl", 255020)]),
    ("mag205.ovl", 0): (("mag205.ovl", 273964), [("mag205.ovl", 222252), ("mag205.ovl", 238636),
                                                 ("mag205.ovl", 255020)]),
    ("mag206.ovl", 0): (("mag206.ovl", 214172), [("mag205_b.17", 680), ("mag205_b.17", 17064),
                                                 ("mag205_b.18", 680), ("mag205_b.18", 17064),
                                                 ("mag205_b.03", 680), ("mag205_b.03", 17064)]),
}


def is_palette(data, offset):
    """A 256-colour CLUT row as these GFs store them: colour 0 black, nearly all with the
    semi-transparency bit."""
    if offset < 0 or offset + 512 > len(data):
        return False
    p = struct.unpack_from("<256H", data, offset)
    return p[0] in (0, 0x8000) and sum(c >> 15 for c in p) >= 240


def raw_textures(fname, k, get):
    """TIMs for model k of magic file fname from RAW_TEXTURES ([] if it isn't listed),
    get(file name) -> its (unpacked) bytes or None. Raises ValueError if the data isn't
    what the table expects (another release of the game?)."""
    entry = RAW_TEXTURES.get((fname, k))
    if entry is None:
        return []
    (pfile, poff), halves = entry
    pdata = get(pfile)
    if pdata is None:
        raise ValueError(f"{pfile} missing")
    tims = []
    for h, (tfile, toff) in enumerate(halves):
        pal = poff + 512 * h
        tdata = get(tfile)
        if tdata is None or toff >= len(tdata) or not is_palette(pdata, pal):
            raise ValueError(f"no texture page {h} at {tfile}+{toff} / palette at {pfile}+{pal}")
        pixels = tdata[toff:toff + HALF]
        pixels += bytes(HALF - len(pixels))      # the last half page may be cut short
        tims.append(raw_tim(pixels, pdata[pal:pal + 512], h))
    return tims
