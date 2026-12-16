"""
Field character models.

- main_chr/dNNN.mch (the field table's first entries): party members and recurring
  characters. TIM offsets (top byte = flags) ending in 0xFFFFFFFF, then the model offset,
  then the TIMs and the model. Their animations aren't in the .mch: each field map's
  character archive carries the ones that map needs.
- each field map's character archive (the .lzk beside its .mim/.dat): a header of
  variable-length entries:
      u32 offset, u32 size, u32 size2,
      main character:  u32 0xD01000nn (nn = main_chr index), u32 0
      other character: u32 TIM offset..., u32 0xFFFFFFFF, u32 model offset
      char name[4] ("d000", "p020", "n012", "o003"...), u8 r, g, b, 0, u32 0xEEEEEEEE
  (a few maps leave out the name, colour and marker), and at each offset an LZS block: for a main character its animations, for any other
  character a whole model (TIMs + model, as in an .mch) whose animations are inside it.

Model (offsets relative to the model's start):
  u32 bones, vertices, texture-animation size, faces, unk, skin groups, unk;
  u16 triangles, quads; u32 offsets: bones, vertices, texture animation, faces, unk,
  skin groups, animations
  bone (64 bytes):   u16 parent (1-based, 0 = none), u16, u16, u16, s16 length, ...
  vertex (8 bytes):  s16 x, y, z, pad  (relative to its bone)
  face (64 bytes):   u8 GPU opcode (0x25 triangle, 0x2D quad)..., u16 vertex[4] at 12,
                     normals at 20, colours at 28, u8 uv[4][2] at 44, u16 texture at 54
  skin group (8):    u16 first vertex, u16 count, u16 bone (1-based), u16 pad
  animations:        u16 count; each: u16 frames, u16 bones; per frame: s16 root
                     offset (two horizontal, then height), then 4 bytes per bone: three
                     10-bit angles (b0 | (b3 & 3) << 8, b1 | (b3 & 0xC) << 6,
                     b2 | (b3 & 0x30) << 4) in 1/1024 turns, about X, Y, Z.
                     In .mch files this section holds one frame, the rest pose (a
                     T-pose), with s16 angles in 1/4096 turns instead.
"""
import struct

import numpy as np

import battle
from psx import TIM, lzs_decompress

FPS = 30                # field animations: one frame per 30 Hz tick
UNITS_PER_METRE = 196.0  # Squall is ~347 units tall: 1.77 m
POS_SCALE = 1
# Field model space: X points down (head at -X), the model faces -Z. Output: Y up, facing +Z.
AXES = np.array([[0.0, -1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])
# animation root offsets are stored (a, b, height above the ground)
POS_AXES = np.array([[0.0, 0.0, -1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])


class FormatError(Exception):
    pass


# --------------------------------------------------------------------------- textures

def tim_list(data, base=0):
    """TIM offset list at base (each u32, flags in the top byte) ending with 0xFFFFFFFF;
    returns (TIMs, offset of the word after the terminator)."""
    tims, p = [], base
    while p + 4 <= len(data):
        w = struct.unpack_from("<I", data, p)[0]
        p += 4
        if w == 0xFFFFFFFF:
            return tims, p
        try:
            tims.append(TIM(data, base + (w & 0xFFFFFF)))
        except (ValueError, struct.error):
            tims.append(None)
        if len(tims) > 32:
            break
    raise FormatError("no TIM list terminator")


# --------------------------------------------------------------------------- model

class FieldModel:
    def __init__(self, data, model_off, tims, wide_anims=None):
        hdr = struct.unpack_from("<7I2H8I", data, model_off)
        (nb, nv, ta_size, nf, _u1, ngroups, _u2, ntri, nquad,
         o_bones, o_verts, o_ta, o_faces, _o_u1, o_groups, o_anims, _o_u2) = hdr
        if not (0 < nb < 128 and 0 < nv < 8192 and nf < 8192 and ngroups < 512):
            raise FormatError("bad model header")
        M = model_off
        self.parents, self.lengths = [], []
        for b in range(nb):
            par, _po, _a, _b, ln = struct.unpack_from("<4Hh", data, M + o_bones + 64 * b)
            self.parents.append(par - 1 if 0 < par <= nb and par - 1 != b else -1)
            self.lengths.append(ln)
        v = np.frombuffer(data, np.int16, nv * 4, M + o_verts).reshape(nv, 4)
        self.verts = v[:, :3].astype(float)
        self.vbones = np.zeros(nv, np.int64)
        for g in range(ngroups):
            first, cnt, bone, _pad = struct.unpack_from("<4H", data, M + o_groups + 8 * g)
            self.vbones[first:first + cnt] = min(max(bone - 1, 0), nb - 1)
        self.tims = tims
        self.faces = []
        for i in range(nf):
            f = M + o_faces + 64 * i
            op = data[f + 3]
            idx = struct.unpack_from("<4H", data, f + 12)
            uv = [(data[f + 44 + 2 * k], data[f + 45 + 2 * k]) for k in range(4)]
            tex = struct.unpack_from("<H", data, f + 54)[0]
            n = 4 if op & 0x08 else 3
            if any(i >= nv for i in idx[:n]):
                continue
            self.faces.append((idx[:n], uv[:n], tex))
        self.anims = read_animations(data, M + o_anims, nb, wide_anims) if o_anims else []
        self.texanims = read_texanims(data[M + o_ta:M + o_ta + ta_size]) if ta_size < 4096 else []

    @property
    def bone_count(self):
        return len(self.parents)


def read_animations(data, p, nbones, wide=None):
    """List of (pos (F,1,3), rot (F,B,3)) in raw units (rotations as 1/4096 turns).
    Rotations are packed in 4 bytes per bone (three 10-bit angles), or with wide (the
    rest pose inside .mch files, and every animation of some NPC models) stored as three
    s16 (6 bytes per bone). wide=None: whichever reads all of the section's animations."""
    if wide is None:
        n = struct.unpack_from("<H", data, p)[0] if p + 2 <= len(data) else 0
        packed, clean = _read_animations(data, p, nbones, False)
        if len(packed) >= n and clean:
            return packed
        # 16-bit angles misread as packed ones fill the packed format's 2 unused bits
        wide_, _ = _read_animations(data, p, nbones, True)
        return wide_ if len(wide_) >= len(packed) else packed
    return _read_animations(data, p, nbones, wide)[0]


def _read_animations(data, p, nbones, wide):
    """(animations, clean): clean is False if a packed rotation has its unused top 2
    bits set (so the data is probably not packed)."""
    clean = True
    if p + 2 > len(data):
        return [], clean
    n = struct.unpack_from("<H", data, p)[0]
    p += 2
    out = []
    for _a in range(min(n, 512)):
        if p + 4 > len(data):
            break
        frames, bones = struct.unpack_from("<2H", data, p)
        p += 4
        per_bone = 6 if wide else 4
        if bones != nbones or frames == 0 or p + frames * (6 + per_bone * bones) > len(data):
            break
        pos = np.zeros((frames, 1, 3))
        rot = np.zeros((frames, bones, 3))
        for f in range(frames):
            pos[f, 0] = struct.unpack_from("<3h", data, p)
            p += 6
            if wide:
                rot[f] = np.frombuffer(data, np.int16, 3 * bones, p).reshape(bones, 3)
                p += 6 * bones
                continue
            raw = np.frombuffer(data, np.uint8, 4 * bones, p).reshape(bones, 4).astype(np.int64)
            p += 4 * bones
            if (raw[:, 3] & 0xC0).any():
                clean = False
            a = raw[:, 0] | ((raw[:, 3] & 3) << 8)
            b = raw[:, 1] | ((raw[:, 3] & 0xC) << 6)
            c = raw[:, 2] | ((raw[:, 3] & 0x30) << 4)
            rot[f] = np.stack([a, b, c], 1) << 2
        out.append((pos, rot))
    return out, clean


def read_texanims(sec):
    """The model's texture animations (its blinking eyes): entries of u8 texture, u8 ?,
    u8 ticks (?), u8 width, height (texels), u8 sprite count, u16 x, y of the area the
    faces use, u16 0, then each sprite's u16 x, y: pictures elsewhere on the texture
    copied over the area. The eyes' area shows them open; sprite 0 is the closed eyes,
    sprite 1 the open ones again."""
    out, o = [], 0
    while o + 12 <= len(sec):
        tex, _unk, ticks, w, h, n = sec[o:o + 6]
        if not n or o + 12 + 4 * n > len(sec):
            break
        dst = struct.unpack_from("<2H", sec, o + 6)
        sprites = [struct.unpack_from("<2H", sec, o + 12 + 4 * k) for k in range(n)]
        out.append(dict(tex=tex, ticks=ticks, size=(w, h), dst=dst, sprites=sprites))
        o += 12 + 4 * n
    return out


BLINK_OPEN = 60         # ticks between blinks in the exported clip (the game's timing varies)


def texanim_clips(m, fm, image_of_tex):
    """Texture animation clips (eye blinks) of a field export.Model."""
    clips = []
    for i, e in enumerate(fm.texanims):
        img = image_of_tex.get(e["tex"])
        if img is None:
            continue
        base = next((mat["rgba"] for mat in m.materials if mat.get("src_image") == img), None)
        if base is None:
            continue
        (dx, dy), (w, h) = e["dst"], e["size"]
        frames = []
        for sx, sy in e["sprites"]:
            f = base.copy()
            src = base[sy:sy + h, sx:sx + w]
            hh, ww = min(src.shape[0], f.shape[0] - dy), min(src.shape[1], f.shape[1] - dx)
            if hh > 0 and ww > 0:
                f[dy:dy + hh, dx:dx + ww] = src[:hh, :ww]
            frames.append(f)
        closed = e["ticks"] or 4
        keys = [(0, 0)] + [(BLINK_OPEN + closed * k, k + 1) for k in range(len(frames))]
        ticks = BLINK_OPEN + closed * len(frames)
        tracks = [dict(material=k, frames=frames, keys=keys)
                  for k, mat in enumerate(m.materials) if mat.get("src_image") == img]
        name = "eye_blink" if len(fm.texanims) == 1 else f"eye_blink_{i + 1}"
        clips.append(dict(name=name, fps=FPS, ticks=ticks, tracks=tracks))
    return clips


def load_mch(data):
    """FieldModel of a main_chr .mch file. Its own animation section holds a single
    frame: the model's rest pose (a T-pose), with 16-bit angles."""
    tims, p = tim_list(data, 0)
    model_off = struct.unpack_from("<I", data, p)[0]
    fm = FieldModel(data, model_off, tims, wide_anims=True)
    fm.rest = fm.anims[0] if fm.anims and len(fm.anims[0][1]) >= 1 else None
    fm.anims = []
    return fm


# --------------------------------------------------------------------------- archives

class ArchiveEntry:
    def __init__(self, name, offset, size, main_index, tim_offsets, model_off, color):
        self.name, self.offset, self.size = name, offset, size
        self.main_index, self.tim_offsets, self.model_off, self.color = main_index, tim_offsets, model_off, color
        self.textures_of = None     # index of the entry whose TIMs this model draws with


def read_archive(data):
    """Entries of a field map's character archive."""
    out = []
    p = 0
    end = len(data)
    while p + 32 <= min(end, 0x2000):
        off, size, _size2 = struct.unpack_from("<3I", data, p)
        if off == 0 or off % 0x800 or off >= len(data) or off < p:
            break                  # blocks start on 2 KiB boundaries
        end = min(end, off)
        q = p + 12
        w = struct.unpack_from("<I", data, q)[0]
        main_index, tim_offs, model_off = None, [], None
        if w & 0xFFFFFF00 == 0xD0100000:
            main_index = w & 0xFF
            q += 8
        else:
            shared = False
            while q + 4 <= len(data):
                w = struct.unpack_from("<I", data, q)[0]
                q += 4
                if w == 0xFFFFFFFF:
                    break
                if w >> 24 == 0xA0:
                    shared = True   # no TIMs of its own (see below)
                    continue
                tim_offs.append(w)
                if len(tim_offs) > 32:
                    raise FormatError("bad archive entry")
            model_off = struct.unpack_from("<I", data, q)[0]
            q += 4
        textures_of = None
        marker = struct.unpack_from("<I", data, q + 8)[0] if q + 12 <= len(data) else None
        if marker == 0xEEEEEEEE or (main_index is None and shared and marker is not None and marker < len(out)):
            # a model flagged 0xA0... has no TIMs: it draws with those of the entry whose
            # index stands where the 0xEEEEEEEE marker would be (e.g. a stack of
            # magazines using the texture of the open magazine before it)
            if marker != 0xEEEEEEEE:
                textures_of = marker
            name = data[q:q + 4].decode("ascii", "replace")
            color = tuple(data[q + 4:q + 7])
            q += 12
        else:
            # some maps (mostly debug ones) list entries without name, colour and marker
            name, color = None, None
        out.append(ArchiveEntry(name, off, size, main_index, tim_offs, model_off, color))
        out[-1].textures_of = textures_of
        p = q
    return out


def entry_data(data, e):
    return lzs_decompress(data, e.offset)


def _tims(block, e):
    tims = []
    for o in e.tim_offsets:
        try:
            tims.append(TIM(block, o & 0xFFFFFF))
        except (ValueError, struct.error):
            tims.append(None)
    return tims


def load_npc(data, e, entries=()):
    """FieldModel of a non-main character entry (its block holds TIMs + model). entries:
    the archive's entries, for a model that draws with another entry's TIMs."""
    block = entry_data(data, e)
    tims = _tims(block, e)
    if e.textures_of is not None and e.textures_of < len(entries):
        src = entries[e.textures_of]
        tims = _tims(entry_data(data, src), src)
    return FieldModel(block, e.model_off, tims)


# --------------------------------------------------------------------------- export

def build_model(name, fm, anims=None, scale=1.0 / UNITS_PER_METRE, bind=None, names=None):
    """export.Model of a FieldModel with its own or the given animations (and their clip
    names); bind: a frame for the bind pose (default: the first animation's first)."""
    skel = battle.Skeleton.__new__(battle.Skeleton)
    skel.parents, skel.lengths, skel.count = fm.parents, fm.lengths, fm.bone_count
    skel.rest = [(0, 0, 0)] * fm.bone_count
    images, mats = [], {}
    polys = []
    for idx, uv, tex in fm.faces:
        t = fm.tims[tex] if tex < len(fm.tims) else None
        # field faces carry no culling flag (battle ones do): keep both sides visible
        if t is None:
            polys.append((idx, np.zeros((len(idx), 2)), -1, True))
            continue
        if tex not in mats:
            mats[tex] = len(images)
            images.append(t.rgba())
        w, h = t.pixel_width, t.height
        polys.append((idx, np.array([[u / w, v / h] for u, v in uv]), mats[tex], True))
    anims = fm.anims if anims is None else anims
    m = battle.to_model(name, skel, fm.verts, fm.vbones, polys, images, anims, scale,
                        pos_scale=POS_SCALE, fps=FPS, rot_order="xyz", axes=AXES, pos_axes=POS_AXES,
                        bind=bind, anim_names=names)
    m.tex_anims = texanim_clips(m, fm, mats)
    return m
