"""
Battle model files (.dat): monsters (c0mNNN, 11 sections), party bodies (dXcNNN, 7
sections) and weapons (dXwNNN, 8 sections). Same layout as the PC version:

  sectioned file: u32 count, u32 offset[count], u32 file size
  skeleton:  u8 bone count, ..., 16 bytes in: 48-byte bones (u16 parent, s16 length, ...)
  geometry:  objects; each = vertex groups (u16 bone, u16 count, s16 xyz...), padding,
             u16 triangles, u16 quads, 8 bytes, 16-byte triangles, 20-byte quads
  animation: u32 count, u32 offsets; each = u8 frame count + a bit stream (root position
             and per-bone rotation deltas, variable-length signed fields)
  textures:  u32 count, u32 offsets, u32 size; 8bpp TIMs at their real VRAM positions,
             faces address them with ordinary GPU tpage/CLUT words

Bones are rotation-only: each sits at the end of its parent (its parent's length along
the parent's local Z axis) and rotates by Ry(y) * Rx(x) * Rz(z), angles in 1/4096 turns.
Vertices are stored relative to their bone, in the same units.

All of this is in PS1 space (Y down). Everything is turned the right way up (180 degrees
about X) and scaled to metres at export, see to_model().
"""
import math
import struct

import numpy as np

import export
from psx import TIM, VRAM, clut_info, tpage_info

# PS1 battle units per metre: puts Squall (26700 units tall in his battle stance) at ~1.65 m
UNITS_PER_METRE = 16384.0
FPS = 15     # battle animations advance one frame every 4 vsyncs at 60 Hz (2 at 30 fps)
POS_SCALE = 16  # root positions are in units of 16 vertex units


class FormatError(Exception):
    pass


def sections(data):
    n = struct.unpack_from("<I", data, 0)[0]
    if not 1 <= n <= 32:
        raise FormatError(f"{n} sections")
    offs = list(struct.unpack_from(f"<{n + 1}I", data, 4))
    if offs[0] != 8 + 4 * n or any(b < a for a, b in zip(offs, offs[1:])) or offs[-1] > len(data) + 4:
        raise FormatError("bad section offsets")
    offs[-1] = min(offs[-1], len(data))
    return [data[a:b] for a, b in zip(offs, offs[1:])]


# --------------------------------------------------------------------------- skeleton

class Skeleton:
    def __init__(self, sec):
        nb = sec[0]
        if nb == 0 or 16 + 48 * nb > len(sec):
            raise FormatError("bad skeleton")
        self.parents, self.lengths, self.rest = [], [], []
        for b in range(nb):
            p, ln, rx, ry, rz = struct.unpack_from("<Hh3h", sec, 16 + 48 * b)
            self.parents.append(-1 if p == 0xFFFF or p >= nb else p)
            self.lengths.append(ln)
            self.rest.append((rx, ry, rz))
        self.count = nb


# --------------------------------------------------------------------------- geometry

class Geometry:
    """Vertices (raw, relative to their bone), their bones, and polygons."""

    def __init__(self, sec):
        nobj = struct.unpack_from("<I", sec, 0)[0]
        if nobj > 64:
            raise FormatError("bad geometry")
        offs = struct.unpack_from(f"<{nobj}I", sec, 4)
        self.verts, self.bones = [], []
        self.polys = []    # (vertex indices tuple, uv tuple, clut, tpage)
        for o in offs:
            base = len(self.verts)
            p = o
            ngroups = struct.unpack_from("<H", sec, p)[0]
            p += 2
            for _g in range(ngroups):
                bone, cnt = struct.unpack_from("<HH", sec, p)
                p += 4
                v = np.frombuffer(sec, np.int16, cnt * 3, p).reshape(cnt, 3)
                self.verts.extend(v.tolist())
                self.bones.extend([bone] * cnt)
                p += 6 * cnt
            p = (p + 3) & ~3
            ntri, nquad = struct.unpack_from("<HH", sec, p)
            p += 12
            for _t in range(ntri):
                a, b, c, uv0, uv1, clut, uv2, tpage = struct.unpack_from("<3H2HH2H", sec, p)
                p += 16
                # vertex C goes with the first UV pair; the top bit of vertex A's index
                # is the "cull back faces" flag (off for hair strands, capes...)
                self.polys.append(((base + (c & 0xFFF), base + (a & 0xFFF), base + (b & 0xFFF)),
                                   (uv0, uv1, uv2), clut, tpage, not a & 0x8000))
            for _q in range(nquad):
                a, b, c, d, uv0, clut, uv1, tpage, uv2, uv3 = struct.unpack_from("<4H6H", sec, p)
                p += 20
                self.polys.append(((base + (a & 0xFFF), base + (b & 0xFFF), base + (c & 0xFFF), base + (d & 0xFFF)),
                                   (uv0, uv1, uv2, uv3), clut, tpage, not a & 0x8000))
            self.end = max(getattr(self, "end", 0), p)
        self.verts = np.array(self.verts, float).reshape(-1, 3)
        self.bones = np.array(self.bones, np.int64)
        n = len(self.verts)
        self.polys = [p for p in self.polys if all(i < n for i in p[0])]


# --------------------------------------------------------------------------- animation

POS_BITS = (3, 6, 9, 16)
ROT_BITS = (3, 6, 8, 12)


class BitReader:
    def __init__(self, data, pos=0):
        self.data = data + b"\0\0\0\0"
        self.bit = pos * 8

    def bits(self, n):
        p = self.bit >> 3
        v = (self.data[p] | self.data[p + 1] << 8 | self.data[p + 2] << 16 | self.data[p + 3] << 24) >> (self.bit & 7)
        v &= (1 << n) - 1
        self.bit += n
        if v & (1 << (n - 1)):
            v -= 1 << n
        return v

    def position(self):
        return self.bits(POS_BITS[self.bits(2) & 3])

    def rotation(self):
        if not self.bits(1) & 1:
            return 0
        return self.bits(ROT_BITS[self.bits(2) & 3])


def read_animation(sec, offset, nbones):
    """(positions (F,3), rotations (F,B,3)) in raw units, accumulated."""
    nframes = sec[offset]
    br = BitReader(sec, offset + 1)
    pos = np.zeros((nframes, 3), np.int64)
    rot = np.zeros((nframes, nbones, 3), np.int64)
    for f in range(nframes):
        d = [br.position(), br.position(), br.position()]
        extra = br.bits(1) & 1
        r = np.zeros((nbones, 3), np.int64)
        for b in range(nbones):
            r[b] = (br.rotation(), br.rotation(), br.rotation())
            if extra:
                for _k in range(3):
                    if br.bits(1) & 1:
                        br.bits(16)
        if f == 0:
            pos[f], rot[f] = d, r
        else:
            pos[f], rot[f] = pos[f - 1] + d, rot[f - 1] + r
        if br.bit > 8 * len(sec):
            raise FormatError("animation runs past its section")
    return pos, rot


def read_animations(sec, nbones):
    if len(sec) < 4:
        return []
    n = struct.unpack_from("<I", sec, 0)[0]
    if n > 512 or 4 + 4 * n > len(sec):
        return []
    offs = struct.unpack_from(f"<{n}I", sec, 4)
    out = []
    for o in offs:
        if o >= len(sec) or sec[o] == 0:
            out.append(None)
            continue
        out.append(read_animation(sec, o, nbones))
    return out


# --------------------------------------------------------------------------- textures

def read_tims(sec):
    if len(sec) < 8:
        return []
    n = struct.unpack_from("<I", sec, 0)[0]
    if n > 64 or 4 + 4 * n > len(sec):
        return []
    out = []
    for o in struct.unpack_from(f"<{n}I", sec, 4):
        try:
            out.append(TIM(sec, o))
        except (ValueError, struct.error):
            pass
    return out


class TextureSet:
    """TIMs placed in a virtual VRAM; maps a face's tpage/CLUT/UVs to (TIM, palette).
    With match_clut, the TIMs are candidates in order of preference (summons draw on
    textures from neighbouring files, several of which use the same VRAM area): a face
    takes the first one that covers both its texture area and its palette row."""

    def __init__(self, tims, match_clut=False):
        self.tims = tims
        self.match_clut = match_clut
        self.vram = VRAM()
        for t in tims:
            self.vram.load_tim(t)
        self.materials = {}     # (tim index, clut) -> material index
        self.images = []

    def locate(self, tpage, clut, uvs):
        """(material index, normalised UVs) for a textured face, or (-1, zeros)."""
        px, py, mode, _abr = tpage_info(tpage)
        ppw = (4, 2, 1, 1)[mode]
        us = [u & 0xFF for u in uvs]
        vs = [u >> 8 for u in uvs]
        cu, cv = min(us), min(vs)
        hit = None
        for i, t in enumerate(self.tims):
            x, y, w, h = t.rect
            if t.mode != mode:
                continue
            tx = (px - x) * ppw
            ty = py - y
            if 0 <= cu + tx < w * ppw and 0 <= cv + ty < h:
                if self.match_clut:
                    cx, cy = clut_info(clut)
                    if t.clut_rect is None or not (t.clut_rect[0] == cx and
                                                   t.clut_rect[1] <= cy < t.clut_rect[1] + t.clut_rect[3]):
                        continue
                hit = (i, tx, ty, t)
                break
        if hit is None:
            return -1, np.zeros((len(uvs), 2))
        i, tx, ty, t = hit
        key = (i, clut)
        if key not in self.materials:
            cx, cy = clut_info(clut)
            n = 16 if mode == 0 else 256
            if self.match_clut:
                pal = t.clut[cy - t.clut_rect[1], :n]
            else:
                pal = self.vram.words[cy, cx:cx + n]
            self.materials[key] = len(self.images)
            self.images.append(t.rgba(palette=pal))
        w, h = t.rect[2] * ppw, t.rect[3]
        uv = np.array([[(u + tx + 0.0) / w, (v + ty + 0.0) / h] for u, v in zip(us, vs)])
        return self.materials[key], uv


# --------------------------------------------------------------------------- posing

def rot_matrices(angles, order="yxz"):
    """(..., 3) raw angles (1/4096 turn) -> (..., 3, 3) rotation matrices, the product of
    the axis rotations in the given order (battle: Ry(y) Rx(x) Rz(z))."""
    a = np.asarray(angles, float) * (2 * math.pi / 4096)
    cx, sx = np.cos(a[..., 0]), np.sin(a[..., 0])
    cy, sy = np.cos(a[..., 1]), np.sin(a[..., 1])
    cz, sz = np.cos(a[..., 2]), np.sin(a[..., 2])
    one, zero = np.ones_like(cx), np.zeros_like(cx)
    rx = np.stack([one, zero, zero, zero, cx, -sx, zero, sx, cx], -1).reshape(a.shape[:-1] + (3, 3))
    ry = np.stack([cy, zero, sy, zero, one, zero, -sy, zero, cy], -1).reshape(a.shape[:-1] + (3, 3))
    rz = np.stack([cz, -sz, zero, sz, cz, zero, zero, zero, one], -1).reshape(a.shape[:-1] + (3, 3))
    m = dict(x=rx, y=ry, z=rz)
    return m[order[0]] @ m[order[1]] @ m[order[2]]


def world_pose(skel, pos, rot, pos_scale=POS_SCALE, rot_order="yxz", pos_axes=None):
    """World rotation (B,3,3) and translation (B,3) of every bone for one frame (raw).
    pos: (R,3) one root position per root bone (in bone order), in position units."""
    R = rot_matrices(rot, rot_order)
    W = np.zeros((skel.count, 3, 3))
    T = np.zeros((skel.count, 3))
    r = 0
    for b in range(skel.count):
        p = skel.parents[b]
        if p < 0:
            W[b], T[b] = R[b], root_offset(pos[min(r, len(pos) - 1)], pos_scale, pos_axes)
            r += 1
        else:
            W[b] = W[p] @ R[b]
            T[b] = W[p] @ np.array([0.0, 0.0, skel.lengths[p]]) + T[p]
    return W, T


def root_offset(pos, pos_scale, pos_axes=None):
    """A root position from an animation frame, in model units. pos_axes (3x3) reorders
    it when the animation stores it in other axes than the model."""
    p = np.asarray(pos, float) * pos_scale
    return p if pos_axes is None else pos_axes @ p


# PS1 battle space (Y down, facing +Z) -> output (Y up, facing +Z): 180 degrees about X
G = np.diag([1.0, -1.0, -1.0])


def to_model(name, skel, verts, vbones, polys, images, anims, scale=1.0 / UNITS_PER_METRE,
             pos_scale=POS_SCALE, fps=FPS, rot_order="yxz", axes=G, pos_axes=None, bind=None,
             anim_names=None):
    """export.Model; bind pose = first frame of the first animation.
    polys: (vertex indices, uv (n,2), material); anims: list of (pos (F,R,3), rot (F,B,3))
    or None. axes: proper rotation from the file's space to output space (Y up, facing
    +Z). bind: a (pos, rot) frame to use as the bind pose instead of the first animation's.
    anim_names: a clip name per animation (default anim_NN)."""
    m = export.Model(name)
    G_Q = export.mat_to_quat(axes)
    nb = skel.count
    first = next((a for a in anims if a is not None), None)
    nroots = sum(1 for p in skel.parents if p < 0)
    if bind is not None:
        bind_pos, bind_rot = bind[0][0], bind[1][0]
    elif first is not None:
        bind_pos, bind_rot = first[0][0], first[1][0]
    else:
        bind_pos, bind_rot = np.zeros((nroots, 3)), np.zeros((nb, 3))
    W, T = world_pose(skel, bind_pos, bind_rot, pos_scale, rot_order, pos_axes)

    # ---- skeleton (local transforms; the turn to Y up goes on the roots)
    def local(pos, rot):
        q = export.mat_to_quat(rot_matrices(rot, rot_order))
        t = np.zeros((nb, 3))
        r = 0
        for b in range(nb):
            p = skel.parents[b]
            if p < 0:
                t[b] = axes @ root_offset(pos[min(r, len(pos) - 1)], pos_scale, pos_axes) * scale
                q[b] = export.qmul(G_Q, q[b])
                r += 1
            else:
                t[b] = (0.0, 0.0, skel.lengths[p] * scale)
        return t, q

    m.parents = list(skel.parents)
    m.bone_names = [f"bone_{b:02d}" for b in range(nb)]
    m.bind_t, m.bind_q = local(bind_pos, bind_rot)
    for i, a in enumerate(anims):
        if a is None:
            continue
        pos, rot = a
        F = len(rot)
        t = np.zeros((F, nb, 3))
        q = np.zeros((F, nb, 4))
        for f in range(F):
            t[f], q[f] = local(pos[f], rot[f])
        for f in range(1, F):        # keep quaternions continuous for interpolation
            flip = np.sum(q[f] * q[f - 1], axis=-1) < 0
            q[f][flip] *= -1
        aname = anim_names[i] if anim_names and i < len(anim_names) else f"anim_{i:02d}"
        m.anims.append(dict(name=aname, fps=fps, t=t, q=q))

    # ---- mesh in the bind pose
    verts = np.asarray(verts, float).reshape(-1, 3)
    bones = np.clip(np.asarray(vbones, np.int64), 0, nb - 1)
    world = np.einsum("nij,nj->ni", W[bones], verts) + T[bones]
    world = (world @ axes.T) * scale
    prims = {}
    for poly in polys:
        idx, uv, mat = poly[:3]
        double = bool(poly[3]) if len(poly) > 3 else False
        pr = prims.setdefault((mat, double), dict(corners=[], uv=[]))
        tris = [(0, 1, 2)] if len(idx) == 3 else [(0, 1, 2), (1, 3, 2)]
        for tri in tris:
            # flipping Y and Z keeps the PS1's clockwise winding; reverse it for glTF
            for k in (tri[0], tri[2], tri[1]):
                pr["corners"].append(idx[k])
                pr["uv"].append(uv[k])
    # one output material per (image, double-sided) pair; variants share the image's PNG
    materials, mat_index = [], {}
    for img_i, double in sorted(prims):
        if img_i < 0:
            mat_index[(img_i, double)] = -1
            continue
        first = next((k for (i, d), k in mat_index.items() if i == img_i and k >= 0), None)
        mat_index[(img_i, double)] = len(materials)
        materials.append(dict(rgba=images[img_i], blend="mask", double_sided=double, src_image=img_i,
                              suffix="_2sided" if double else "",
                              image=first if first is not None else len(materials)))
    # Which side of its surface each face corner is on: thin parts are often two faces
    # back to back on the same vertices (Creeps, manes, capes), and a vertex normal
    # averaged over both cancels out. A vertex gets one normal per side: the side of its
    # largest face, and the opposite one.
    side = {}
    if prims:
        all_c = np.concatenate([np.array(prims[k]["corners"], np.int64) for k in sorted(prims)])
        tri_p = world[all_c].reshape(-1, 3, 3)
        fn = np.cross(tri_p[:, 1] - tri_p[:, 0], tri_p[:, 2] - tri_p[:, 0])
        fn_c = np.repeat(fn, 3, axis=0)
        area = np.linalg.norm(fn_c, axis=1)
        ref = {}
        for c, a, n in zip(all_c.tolist(), area, fn_c):
            if c not in ref or a > ref[c][0]:
                ref[c] = (a, n)
        flags = np.array([float(n @ ref[c][1] < 0) for c, n in zip(all_c.tolist(), fn_c)])
        o = 0
        for k in sorted(prims):
            n = len(prims[k]["corners"])
            side[k] = flags[o:o + n]
            o += n
    mesh = []
    for key in sorted(prims):
        pr = prims[key]
        mat = mat_index[key]
        corners = np.array(pr["corners"], np.int64)
        uv = np.array(pr["uv"], float)
        # one output vertex per distinct (vertex, side, uv)
        k2 = np.concatenate([corners[:, None].astype(float), side[key][:, None], np.round(uv * 8192)], axis=1)
        uniq, inv = np.unique(k2, axis=0, return_inverse=True)
        src = uniq[:, 0].astype(np.int64)
        mesh.append(dict(material=mat, pos=world[src].astype(np.float32),
                         uv=(uniq[:, 2:4] / 8192).astype(np.float32),
                         tris=inv.reshape(-1, 3).astype(np.uint32), joint=bones[src].astype(np.uint16),
                         src=src * 2 + uniq[:, 1].astype(np.int64)))
    if mesh:     # smooth normals shared by every copy of a source vertex (on one side)
        offs = np.cumsum([0] + [len(p["pos"]) for p in mesh])
        allpos = np.vstack([p["pos"] for p in mesh])
        alltri = np.vstack([p["tris"] + offs[i] for i, p in enumerate(mesh)])
        nrm = export.smooth_normals(allpos, alltri, keys=np.concatenate([p["src"] for p in mesh]))
        for i, p in enumerate(mesh):
            p["nrm"] = nrm[offs[i]:offs[i + 1]]
            del p["src"]
    m.meshes = [(name, mesh)]
    m.materials = materials
    return m


# --------------------------------------------------------------------------- files

class BattleFile:
    """One battle .dat: a monster (11 sections), a party body (7) or a weapon (8, or 5
    for weapons with no skeleton of their own, whose vertices use the body's bones)."""

    def __init__(self, data):
        secs = sections(data)
        self.secs = secs
        s0 = secs[0]
        self.skel = Skeleton(s0) if len(s0) >= 16 and len(s0) == 16 + 48 * s0[0] else None
        gi = 1 if self.skel else 0
        self.geom = Geometry(secs[gi])
        nb = self.skel.count if self.skel else 0
        self.anims = read_animations(secs[2], nb) if self.skel and len(secs) > 2 else []
        tims = []
        for sec in reversed(secs[gi + 1:]):
            tims = read_tims(sec)
            if tims:
                break
        self.textures = TextureSet(tims)
        self.name = monster_name(secs[6]) if len(secs) == 11 else None
        # monsters (11 sections) and party bodies (7, 10) have their dynamic textures in section 4
        self.dyntex = read_dyntex(secs[3]) if self.skel and len(secs) in (7, 10, 11) else []


# --------------------------------------------------------------------------- dynamic textures

def read_dyntex(sec):
    """Section 4: rectangles the game repaints in VRAM (blinking eyes, mouths, flickering
    lights...). A u16 offset table (0 = no entry; the sequences and the engine name entries
    by their slot), then per entry: u8 texture (the model's n-th TIM), u8 x, y of the
    destination (x in VRAM halfwords), u8 width (halfwords), height, u8 sprites - 1,
    u8 speed (sprites per tick x 8 when the sequences step through them; 0: they set
    them), u8 0, then each sprite's u8 x, y: pictures elsewhere on the same texture,
    copied over the destination; sprite 0 is the resting one. (Format: HobbitDur's FF8
    Ultimate Editor and the FF8 modding wiki.) -> [dict(slot, tex, dst, size, speed, sprites)]"""
    out = []
    if len(sec) < 10:
        return out
    offs, first, i = [], None, 0
    while 2 * i + 2 <= len(sec) and (first is None or 2 * i < first):
        o = struct.unpack_from("<H", sec, 2 * i)[0]
        if o >= len(sec) - 1:
            break
        offs.append(o)
        if o and (first is None or o < first):
            first = o
        i += 1
    for slot, o in enumerate(offs):
        if not o or o + 8 > len(sec):
            continue
        n = sec[o + 5] + 1
        if o + 8 + 2 * n > len(sec):
            continue
        out.append(dict(slot=slot, tex=sec[o], dst=(sec[o + 1], sec[o + 2]), size=(sec[o + 3], sec[o + 4]),
                        speed=sec[o + 6],
                        sprites=[(sec[o + 8 + 2 * k], sec[o + 9 + 2 * k]) for k in range(n)]))
    return out


BLINK_TICKS = 37        # the idle blink: the closed sprite for a tick every 15-59 ticks


def dyntex_timeline(e):
    """(clip length in ticks, [(tick, sprite)]) of a dynamic texture entry played on its
    own: a two-sprite entry the engine sets (speed 0) is an eye blink; the others step
    through their sprites (speed / 8 sprites per tick, one per tick for the ones the
    sequences set frame by frame)."""
    n = len(e["sprites"])
    if e["speed"] == 0 and n == 2:
        return BLINK_TICKS, [(0, 0), (BLINK_TICKS - 1, 1)]
    step = e["speed"] if e["speed"] else 8
    keys, t = [], 0
    while True:
        k = (t * step) // 8
        if k >= n:
            break
        if not keys or keys[-1][1] != k:
            keys.append((t, k))
        t += 1
    return t, keys


def dyntex_frames(rgba, mode, e):
    """The texture picture (H,W,4) with entry e's destination repainted by each sprite."""
    ppw = (4, 2, 1, 1)[mode]
    (dx, dy), (w, h) = e["dst"], e["size"]
    dx, w = dx * ppw, w * ppw
    out = []
    for sx, sy in e["sprites"]:
        sx *= ppw
        f = rgba.copy()
        src = rgba[sy:sy + h, sx:sx + w]
        hh, ww = min(src.shape[0], f.shape[0] - dy), min(src.shape[1], f.shape[1] - dx)
        if hh > 0 and ww > 0:
            f[dy:dy + hh, dx:dx + ww] = src[:hh, :ww]
        out.append(f)
    return out


def monster_name(sec7):
    """The monster's name from its info section (FF8 text encoding)."""
    from ff8text import decode
    return decode(sec7[:24])


# The few animations whose role is the same in every file (the battle engine plays them
# by number): a party member's idle, low-HP kneel and KO; a monster's idle.
PARTY_ANIMS = {0: "idle", 1: "low_hp", 2: "ko"}
MONSTER_ANIMS = {0: "idle"}


def clip_names(count, labels):
    return [f"anim_{i:02d}_{labels[i]}" if i in labels else f"anim_{i:02d}" for i in range(count)]


_BONE_NAMES = None


def bone_names(code, count):
    """Hand-made bone names for battle file code (c0m001, d0c000, d0w000...) from
    bone_names.json (HobbitDur's FF8 Ultimate Editor, GPL-3), or None if it has none or
    not as many as the skeleton has bones."""
    global _BONE_NAMES
    if _BONE_NAMES is None:
        import json
        import os
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bone_names.json")
        try:
            with open(path, encoding="utf-8") as f:
                _BONE_NAMES = json.load(f)
        except (OSError, ValueError):
            _BONE_NAMES = {}
    names = _BONE_NAMES.get(f"{code}.dat")
    return list(names) if names and len(names) == count else None


def _unique_bone_names(names):
    """Names usable as COLLADA sids and Blender bone names: words joined by _, unique."""
    out, seen = [], set()
    for n in names:
        base = "_".join("".join(c if c.isalnum() else " " for c in n).split()) or "bone"
        cand, k = base, 2
        while cand.lower() in seen:
            cand, k = f"{base}_{k}", k + 1
        seen.add(cand.lower())
        out.append(cand)
    return out


def build_model(name, parts, scale=1.0 / UNITS_PER_METRE, labels=None, clip_list=None, part_bones=None):
    """One skinned export.Model from BattleFiles that share a timeline: a monster alone, or
    a party body plus a weapon. Each part with a skeleton adds its bones (its root becomes
    another root of the model); a part without one uses the bones of the part before it.
    Clip i plays animation i of every part together. clip_list: explicit clip names
    (instead of anim_NN plus labels). part_bones: per part, its bone names or None
    (bone_NN)."""
    skel = Skeleton.__new__(Skeleton)
    skel.parents, skel.lengths, skel.rest = [], [], []
    verts, vbones, polys, images = [], [], [], []
    dyntex = []
    anims = None
    bnames = []
    prev_base = 0
    for part in parts:
        if part.skel:
            base = len(skel.parents)
            given = part_bones[parts.index(part)] if part_bones else None
            bnames += given or [f"bone_{base + b:02d}" for b in range(len(part.skel.parents))]
            skel.parents += [p + base if p >= 0 else -1 for p in part.skel.parents]
            skel.lengths += part.skel.lengths
            skel.rest += part.skel.rest
            pa = [None if a is None else (a[0][:, None, :], a[1]) for a in part.anims]
            if anims is None:
                anims = pa
            else:
                merged = []
                for i in range(min(len(anims), len(pa))):
                    a, b = anims[i], pa[i]
                    if a is None or b is None:
                        merged.append(None)
                        continue
                    F = min(len(a[1]), len(b[1]))
                    merged.append((np.concatenate([a[0][:F], b[0][:F]], 1),
                                   np.concatenate([a[1][:F], b[1][:F]], 1)))
                anims = merged
            prev_base = base
        vo = len(verts)
        verts.extend(part.geom.verts.tolist())
        vbones.extend((part.geom.bones + prev_base).tolist())
        mo = len(images)
        for idx, uvs, clut, tpage, double in part.geom.polys:
            mat, uv = part.textures.locate(tpage, clut, uvs)
            polys.append((tuple(i + vo for i in idx), uv, mat + mo if mat >= 0 else -1, double))
        images.extend(part.textures.images)
        for e in getattr(part, "dyntex", ()):
            if e["tex"] >= len(part.textures.tims):
                continue
            mode = part.textures.tims[e["tex"]].mode
            per_image = {mo + k: dyntex_frames(part.textures.images[k], mode, e)
                         for (ti, _clut), k in part.textures.materials.items() if ti == e["tex"]}
            if per_image:
                dyntex.append((e, per_image))
    skel.count = len(skel.parents)
    if labels is None:
        labels = MONSTER_ANIMS if parts and parts[0].name is not None else PARTY_ANIMS
    anims = anims or []
    m = to_model(name, skel, verts, vbones, polys, images, anims, scale,
                 anim_names=clip_list or clip_names(len(anims), labels))
    if part_bones and any(part_bones) and len(bnames) == len(m.parents):
        m.bone_names = _unique_bone_names(bnames)
    m.tex_anims = dyntex_clips(m, dyntex)
    return m


def dyntex_clips(m, dyntex):
    """Texture animation clips of an export.Model from [(entry, {image: frames})]."""
    clips = []
    blinks = sum(1 for e, _ in dyntex if e["speed"] == 0 and len(e["sprites"]) == 2)
    nblink = 0
    for e, per_image in dyntex:
        ticks, keys = dyntex_timeline(e)
        if e["speed"] == 0 and len(e["sprites"]) == 2:
            nblink += 1
            name = "eye_blink" if blinks == 1 else f"eye_blink_{nblink}"
        else:
            name = f"texture_{e['slot']:02d}"
        tracks = [dict(material=k, frames=per_image[mat["src_image"]], keys=[(t, s + 1) for t, s in keys])
                  for k, mat in enumerate(m.materials) if mat.get("src_image") in per_image]
        if tracks:
            clips.append(dict(name=name, fps=FPS, ticks=ticks, tracks=tracks))
    return clips


def skeleton_only(bf):
    """A copy of a BattleFile keeping its bones and animations but no polygons (to carry a
    weapon that has no skeleton of its own)."""
    out = BattleFile.__new__(BattleFile)
    out.secs, out.skel, out.anims, out.name = bf.secs, bf.skel, bf.anims, bf.name
    out.geom = Geometry.__new__(Geometry)
    out.geom.verts = np.zeros((0, 3))
    out.geom.bones = np.zeros(0, np.int64)
    out.geom.polys = []
    out.textures = TextureSet([])
    return out
