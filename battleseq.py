"""
Names for battle animations, from the animation sequences that play them.

A battle file's animations are only numbers; what plays them is the file's animation
sequences: small byte-code programs (one per action) run by the battle engine, where an
op code below 0x80 plays the animation of that number and A0 XX plays animation XX
without waiting. The engine picks the sequence by number:
- party members (sequences in the weapon file, or in the body when it has no weapon
  file): one fixed sequence per action or state (idle, hit, magic, victory...);
- monsters: sequence 1 is the idle stance and 8 the entrance; every ability in the
  monster's list (section 7) names the sequence it plays, and the ability's name is in
  kernel.bin (magic, item or enemy attack names).
So an animation is named after the first sequence that plays it.

The op code sizes and the meaning of the party sequence numbers come from HobbitDur's
research (FF8 Modding Wiki, and the FF8 Ultimate Editor's IfritSeq, GPL-3), which
follows the PC executable's sequence interpreter.
"""
import struct

from ff8text import decode

# --------------------------------------------------------------------------- byte code

# parameter bytes of the fixed-size op codes (C0-E3: by the low 2 bits)
_SIZES = {
    0x80: 1, 0x81: 1, 0x82: 0, 0x83: 1, 0x84: 1, 0x85: 0, 0x86: 0, 0x90: 1, 0x91: 2,
    0x92: 1, 0x93: 2, 0x94: 0, 0x95: 0, 0x96: 3, 0x9A: 1, 0x9B: 2, 0x9C: 0, 0x9D: 0,
    0x9E: 2, 0xA0: 1, 0xA1: 0, 0xA2: 0, 0xA3: 0, 0xA4: 0, 0xA5: 1, 0xA6: 9, 0xA7: 1,
    0xA8: 1, 0xA9: 0, 0xAA: 0, 0xAC: 1, 0xAD: 4, 0xAE: 5, 0xAF: 1, 0xB2: 0, 0xB7: 0,
    0xB9: 1, 0xBA: 0, 0xBB: 0, 0xBC: 1, 0xBD: 2, 0xBE: 1, 0xBF: 1, 0xE4: 0, 0xE5: 1,
}
for _op in range(0xC0, 0xE4):
    _SIZES[_op] = (2, 1, 1, 1)[_op & 3]
for _op in range(0xE6, 0xED):
    _SIZES[_op] = 1                 # jumps, 8-bit offset
for _op in range(0xED, 0xF4):
    _SIZES[_op] = 2                 # jumps, 16-bit offset
FF_LISTS = {0x99: True, 0xB1: True, 0x9F: False}   # parameters up to FF (bone id first?)
SOUNDS = (0x97, 0x98, 0xB5, 0xB6, 0xB8)           # id, flag, channel mask if flag & 2
HITS = (0xB0, 0xB4)                               # id, flag, flag-selected bytes
RENZOKUKEN = 0xAB                                 # 2 parameter bytes
PLAY_ASYNC = 0xA0


def animations_played(seq):
    """The animation numbers a sequence plays, in order, without repeats. Stops at an op
    code whose size is unknown (the rest can't be read)."""
    out, i, n = [], 0, len(seq)
    while i < n:
        op = seq[i]
        i += 1
        anim = None
        if op < 0x80:
            anim = op
        elif op in FF_LISTS:
            if FF_LISTS[op]:
                i += 1
            while i < n and seq[i] != 0xFF:
                i += 1
            i += 1
        elif op in SOUNDS:
            flag = seq[i + 1] if i + 1 < n else 0
            i += 3 if flag & 2 else 2
        elif op in HITS:
            flag = seq[i + 1] if i + 1 < n else 0
            i += 2 + sum(1 for bit in (1, 2, 4) if flag & bit)
            if flag & 8:
                i += 1
            elif not flag & 0x10 and flag & 0x40:
                i += 6
        elif op == RENZOKUKEN:
            i += 2
        elif op in _SIZES:
            if op == PLAY_ASYNC and i < n:
                anim = seq[i]
            i += _SIZES[op]
        elif op < 0xC0:
            pass                    # unknown action op codes are no-ops for the engine
        else:
            break
        if anim is not None and anim not in out:
            out.append(anim)
    return out


def sequences(sec):
    """{index: bytes} of an animation sequence section (sequence number = index + 1)."""
    if len(sec) < 2:
        return {}
    n = struct.unpack_from("<H", sec, 0)[0]
    if not 0 < n < 512 or 2 + 2 * n > len(sec):
        return {}
    starts = list(struct.unpack_from(f"<{n}H", sec, 2))
    ends = sorted(set(s for s in starts if s) | {len(sec)})
    out = {}
    for k, s in enumerate(starts):
        if s and s < len(sec):
            out[k] = sec[s:next(e for e in ends if e > s)]
    return out


# --------------------------------------------------------------------------- names

# party sequences: number -> label (the engine plays one per action or state)
PARTY_SEQUENCES = {
    1: "idle", 2: "low_hp", 3: "ko", 4: "hit_to_low_hp", 5: "hit", 6: "hit_critical",
    8: "entrance", 9: "ready", 10: "draw_failed", 11: "magic", 12: "stand", 13: "attack",
    14: "summon_gf", 15: "item", 16: "run_away", 17: "escaped", 18: "victory",
    19: "to_ready", 20: "gf_return", 21: "limit_break", 22: "draw_defend_again",
    23: "to_draw_defend", 24: "kamikaze", 25: "darkside", 26: "run_away_2",
    27: "draw_stock", 28: "limit_break_2", 29: "defend_again", 30: "draw_stock_magic",
}
MONSTER_SEQUENCES = {1: "idle", 8: "entrance"}
# enemy attacks without a name in kernel.bin
GENERIC_ATTACKS = {1: "turn", 2: "attack", 3: "attack", 4: "attack"}


def sequence_section(bf):
    """The animation sequence section of a BattleFile, by its section count: monsters
    (11) 5th, weapons (8) 4th, weapons without bones (5) 2nd, bodies without a weapon
    file (10) 6th; plain bodies (7) have none."""
    idx = {11: 4, 8: 3, 5: 1, 10: 5}.get(len(bf.secs))
    return bf.secs[idx] if idx is not None else b""


class Kernel:
    """The ability names in kernel.bin: magic, battle items, enemy attacks."""

    def __init__(self, data):
        n = struct.unpack_from("<I", data, 0)[0]
        offs = list(struct.unpack_from(f"<{n}I", data, 4)) + [len(data)]
        sec = [data[offs[i]:offs[i + 1]] for i in range(n)]
        self.magic = self._names(sec[1], 60, sec[32])
        self.attacks = self._names(sec[3], 20, sec[34])
        self.items = self._names(sec[7], 24, sec[38])

    @staticmethod
    def _names(table, size, text):
        out = []
        for j in range(len(table) // size):
            o = struct.unpack_from("<H", table, j * size)[0]
            out.append(decode(text[o:o + 64]) or None if o < len(text) else None)
        return out

    @staticmethod
    def find(img):
        """kernel.bin among the IMG's root files: 56 sections whose offsets end at its size."""
        for lba, size in img.root:
            if not 20000 < size < 80000:
                continue
            try:
                data = img.read(lba, size)
            except Exception:
                continue
            if struct.unpack_from("<I", data, 0)[0] != 56:
                continue
            offs = struct.unpack_from("<56I", data, 4)
            if offs[0] == 4 + 4 * 56 and list(offs) == sorted(offs) and offs[-1] < size:
                try:
                    return Kernel(data)
                except (struct.error, IndexError):
                    return None
        return None

    def ability(self, kind, ident):
        table = {2: self.magic, 4: self.items, 8: self.attacks, 236: self.attacks}.get(kind)
        if table is None:
            return None
        name = table[ident] if 0 <= ident < len(table) else None
        if name is None and kind in (8, 236):
            name = GENERIC_ATTACKS.get(ident)
        return name


def monster_abilities(sec7):
    """[(type, sequence, ability id)] of a monster's three ability lists."""
    out = []
    for base in (52, 116, 180):
        for j in range(16):
            if base + 4 * j + 4 <= len(sec7):
                kind, seq, ident = struct.unpack_from("<BBH", sec7, base + 4 * j)
                if kind:
                    out.append((kind, seq, ident))
    return out


def label(text):
    return "_".join("".join(c if c.isalnum() else " " for c in text).split())


def animation_labels(bf, kernel=None, party=False):
    """{animation number: label} for a BattleFile (the weapon file for a party member)."""
    seqs = sequences(sequence_section(bf))
    named = []                                  # (sequence, label), in priority order
    for s, text in sorted((PARTY_SEQUENCES if party else MONSTER_SEQUENCES).items()):
        named.append((s, text))
    if not party and kernel is not None and len(bf.secs) == 11:
        for kind, s, ident in monster_abilities(bf.secs[6]):
            name = kernel.ability(kind, ident)
            if name:
                named.append((s, label(name)))
    out = {}
    for s, text in named:                       # sequence numbers count from 1
        for a in animations_played(seqs.get(s - 1, b"")):
            out.setdefault(a, text)
    return out
