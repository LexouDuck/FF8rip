"""
Summoned creatures (Guardian Forces and the like) that are ordinary skinned battle models:
4-section containers (skeleton, geometry, animations, an empty trailer) laid out like the
first sections of a monster file. They are either a whole file of their magic group
(Quezacotl, Shiva, Siren, Pandemona, Doomtrain, Diablos, Odin, Gilgamesh...) or embedded
in the group's overlay code (magNNN.ovl: Angelo, Carbuncle, Phoenix, MiniMog...).

Their textures are TIMs elsewhere in the group (or in the overlay), uploaded to the VRAM
position in their header; several files of a group often share a VRAM area, so a face
takes the first candidate TIM that covers both its texture area and its palette row.

The GFs with a cinematic of their own (Ifrit, Bahamut, Cerberus, Alexander, the Brothers,
Eden, Leviathan) use a different, script-driven format and aren't covered.
"""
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
