"""
Field map scripts, read for one thing: who talks. Each field map's .dat file (just before
its character archive in the field table, LZS-compressed) holds the map's script (JSM)
and its dialogue (MSD). An entity's script picks its model with SETMODEL (an index into
the map's character archive) and shows dialogue with MES/AMES/... ; FF8's dialogue
starts with the speaker's name on its own line ("Quistis", "Garden Faculty"...), so a
model can be named after what its entities say.

Layout from Deling (FieldPS, JsmFile, JsmOpcode).
"""
import collections
import struct

from ff8text import decode
from psx import lzs_decompress

# .dat sections: inf, ca, id, map, msk, rat, mrt, akao, msd, pmd, jsm (+ end)
DAT_SECTIONS = 12
MSD, JSM = 8, 10

# JSM opcodes (key = top byte of a 32-bit opcode that has a parameter)
PSHN_L = 7
SETMODEL = 43
MESW, MES = 70, 71
AMESW, AMES = 100, 101
RAMESW = 278
AASK = 111
TALK_METHOD = 2      # entity methods: 0 init, 1 default (loop), 2 talk, 3 push...


def dat_sections(raw):
    """The sections of a field .dat (LZS-compressed or not) as a list of bytes, or None."""
    for data in (raw, None):
        if data is None:
            try:
                data = lzs_decompress(raw)
            except Exception:
                return None
        if len(data) < 4 * DAT_SECTIONS:
            continue
        pos = list(struct.unpack_from(f"<{DAT_SECTIONS}I", data, 0))
        mem = pos[0] - 4 * DAT_SECTIONS
        pos = [p - mem for p in pos]
        if pos[0] == 4 * DAT_SECTIONS and pos[-1] == len(data) and pos == sorted(pos):
            return [data[pos[i]:pos[i + 1]] for i in range(DAT_SECTIONS - 1)]
    return None


def messages(msd):
    if len(msd) < 4:
        return []
    n = struct.unpack_from("<I", msd, 0)[0] // 4
    if not 0 < n <= len(msd) // 4:
        return []
    offs = list(struct.unpack_from(f"<{n}I", msd, 0)) + [len(msd)]
    return [msd[offs[i]:offs[i + 1]] for i in range(n) if offs[i] <= offs[i + 1] <= len(msd)]


def speaker(msg):
    """The speaker's name heading a message ("Quistis"), or None (no name line, or a
    party member's name given by a control code)."""
    end = msg.find(b"\x02")
    if end <= 0 or end > 40:
        return None
    head = msg[:end]
    if any(b < 0x20 for b in head):      # name variables ({Squall}...) and other codes
        return None
    if msg[end + 1:end + 2] != b"\x3f":  # the line after a name opens a quote (“)
        return None
    name = decode(head)
    if not name or any(c in name for c in "“”\"…?!") or len(name) > 30:
        return None
    return name


def _opcode(op):
    """(key, parameter): opcodes with the top byte set carry a 24-bit signed parameter."""
    if op >> 24:
        p = op & 0xFFFFFF
        return op >> 24, p - 0x1000000 if p & 0x800000 else p
    return op, None


def entities(jsm):
    """For every 'other' entity (not a line, door or background) of a map script:
    (model index or None, {method number: [message ids]})."""
    if len(jsm) < 8:
        return []
    n_doors, n_lines, n_bgs, n_other, o_pos, o_data = struct.unpack_from("<4B2H", jsm, 0)
    n_groups = (o_pos - 8) // 2
    n_scripts = (o_data - o_pos) // 2
    if n_groups != n_doors + n_lines + n_bgs + n_other or o_data > len(jsm):
        return []
    groups = []
    for i in range(n_groups):
        g = struct.unpack_from("<H", jsm, 8 + 2 * i)[0]
        label, count = g >> 7, g & 0x7F
        if label + count + 1 >= n_scripts:          # older layout
            label, count = g & 0xFF, g >> 8
        groups.append((i, label, count + 1))
    starts = []
    for i in range(n_scripts):
        p = struct.unpack_from("<H", jsm, o_pos + 2 * i)[0]
        if i and p == 0:
            break
        starts.append(p & 0x7FFF)
    starts.append((len(jsm) - o_data) // 4)
    out = []
    first_other = n_lines + n_doors + n_bgs
    for i, label, count in groups:
        if i < first_other:
            continue
        model, said = None, collections.defaultdict(list)
        for m in range(count):
            k = label + m
            if k + 1 >= len(starts):
                break
            a, b = starts[k], starts[k + 1]
            ops = [_opcode(o) for o in struct.unpack_from(f"<{max(b - a, 0)}I", jsm, o_data + 4 * a)]
            for j, (key, param) in enumerate(ops):
                if key == SETMODEL and param is not None:
                    model = param
                    continue
                back = {MES: 1, MESW: 1, AMES: 3, AMESW: 3, RAMESW: 3, AASK: 7}.get(key)
                if back and j >= back and ops[j - back][0] == PSHN_L:
                    said[m].append(ops[j - back][1])
        out.append((model, dict(said)))
    return out


def model_speakers(dat_raw):
    """{model index in the map's archive: Counter of speaker names}: the names heading
    the dialogue that the entities using that model show when talked to (or, for
    entities that aren't talked to, anywhere in their script)."""
    secs = dat_sections(dat_raw)
    if secs is None:
        return {}
    msgs = messages(secs[MSD])
    out = collections.defaultdict(collections.Counter)
    for model, said in entities(secs[JSM]):
        if model is None:
            continue
        ids = said.get(TALK_METHOD) or [i for v in said.values() for i in v]
        for i in ids:
            if 0 <= i < len(msgs):
                name = speaker(msgs[i])
                if name:
                    out[model][name] += 1
    return out
