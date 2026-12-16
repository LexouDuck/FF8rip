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
data file. Their textures are headerless and aren't found yet.
"""
import re
import struct

import battle
from psx import find_tims, looks_like_lzs, lzs_decompress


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
