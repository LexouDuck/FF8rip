"""
Battle stages (aNstgNNN.x, LZS-compressed): the scenery battles take place in.

After a camera section comes the geometry section: u32 6, then 7 offsets relative to
it (four object groups, an unused texture offset, the texture, end of file). Each group:
u32 count, offsets to settings and to a model list; each model: bytes 01 00 01 00,
u16 vertex count, s16 xyz vertices, padding, u16 triangles, u16 quads, 4 bytes, then
  triangle (20 bytes): u16 a, b, c, u8 uv0, uv1, u16 clut, uv2, u8 tpage, u8 hide,
                       u8 r, g, b, u8 flags (2 = additive)
  quad (24 bytes):     u16 a, b, c, d, uv0, u16 clut, uv1, u8 tpage, u8 hide, uv2, uv3,
                       u8 r, g, b, u8 flags
Unlike battle models, stages are stored Y up (the ground is at y = 0, walls and sky
above it); kept as they are, with the PS1's winding, every ground polygon faces up, so no
axis change is needed. The texture is one TIM (8bpp, several texture pages wide, many palettes). The fourth
group is the sky (it slowly turns in some stages).
"""
import struct

import numpy as np

import export
from psx import TIM, lzs_decompress

# stage vertices are in battle root-position units (16 battle model vertex units)
UNITS_PER_METRE = 16384.0 / 16
GROUP_NAMES = ("scenery", "ground", "objects", "sky")


class FormatError(Exception):
    pass


def geometry_offset(d):
    for o in range(0, min(len(d) - 32, 1 << 16), 4):
        if struct.unpack_from("<I", d, o)[0] == 6 and o + struct.unpack_from("<I", d, o + 28)[0] == len(d):
            return o
    raise FormatError("no geometry section")


class Stage:
    def __init__(self, data):
        d = lzs_decompress(data) if struct.unpack_from("<I", data, 0)[0] + 4 <= len(data) + 8 else data
        o = geometry_offset(d)
        ptr = [o + x for x in struct.unpack_from("<7I", d, o + 4)]
        self.tim = TIM(d, ptr[5])
        self.groups = []
        for g in range(4):
            p = ptr[g]
            _n, _s1, olist, _s2, _eof = struct.unpack_from("<5I", d, p)
            lp = p + olist
            count = struct.unpack_from("<I", d, lp)[0]
            models = []
            for k in range(min(count, 256)):
                mp = lp + struct.unpack_from("<I", d, lp + 4 + 4 * k)[0]
                try:
                    models.append(self._model(d, mp))
                except (struct.error, FormatError):
                    pass
            self.groups.append(models)

    @staticmethod
    def _model(d, p):
        if struct.unpack_from("<I", d, p)[0] != 0x00010001:
            raise FormatError("unusual model")
        nv = struct.unpack_from("<H", d, p + 4)[0]
        q = p + 6
        verts = np.frombuffer(d, np.int16, nv * 3, q).reshape(nv, 3).astype(float)
        q += 6 * nv
        q += (q % 4) + 4
        ntri, nquad = struct.unpack_from("<2H", d, q)
        q += 8
        polys = []
        for _t in range(ntri):
            a, b, c, uv0, uv1, clut, uv2, tp, hide, r, g, bl, flags = struct.unpack_from("<3H2HHH6B", d, q)
            q += 20
            # the first UV pair goes with vertex C, as in battle models
            polys.append(((c, a, b), (uv0, uv1, uv2), clut, tp, hide, (r, g, bl), flags))
        for _q in range(nquad):
            a, b, c, dd, uv0, clut, uv1, tp, hide, uv2, uv3, r, g, bl, flags = struct.unpack_from("<4H3H2B2H4B", d, q)
            q += 24
            polys.append(((a, b, c, dd), (uv0, uv1, uv2, uv3), clut, tp, hide, (r, g, bl), flags))
        polys = [p for p in polys if all(i < nv for i in p[0])]
        return verts, polys


BLEND_NAMES = {0: "_half", 1: "_add", 2: "_sub", 3: "_addquarter"}


# Animated stage textures (lava, water, fountains...). The PS1 game animates them in code
# (the stage file's MIPS section calls the battle engine), not with data, so this table is
# OpenVIII's (Core/Battle/Stage/Stage.cs), worked out by watching the game: by stage
# number, "uv": the faces of texture page `page` whose UVs lie in the rectangle x, y,
# w x h (texels) step through a grid of cols x rows frames of that size laid out right
# (or down, top_down) of it, frame_ms each (pause_ms more on the frames up to `skip`),
# looping back to frame `skip` (or back and forth, reversible); "copy": frames of that
# grid are copied over its first cell instead (the texture changes, not the UVs).
STAGE_ANIMS = {
    8: [dict(kind="copy", w=32, h=96, page=2, cols=6, rows=1, y=128, skip=3)],
    20: [dict(kind="uv", w=64, h=128, page=2, cols=4, rows=2)],
    30: [dict(kind="uv", w=64, h=64, page=4, cols=4, rows=2, skip=0)],
    31: [dict(kind="uv", w=64, h=64, page=4, cols=4, rows=2, skip=0)],
    48: [dict(kind="uv", w=84, h=32, page=4, cols=3, rows=3, count=8, x=0, y=32)],
    51: [dict(kind="uv", w=64, h=64, page=0, cols=4, rows=2, skip=0)],
    52: [dict(kind="uv", w=64, h=64, page=0, cols=4, rows=1, skip=0)],
    79: [dict(kind="uv", w=32, h=64, page=4, cols=8, rows=1, y=192, skip=0)],
    107: [dict(kind="uv", w=128, h=32, page=4, cols=2, rows=4, top_down=True, reversible=True,
              frame_ms=200, pause_ms=500)],
    147: [dict(kind="uv", w=32, h=32, page=2, cols=8, rows=2, y=192),
          dict(kind="uv", w=32, h=32, page=1, cols=1, rows=3, x=96, y=160)],
}
STAGE_ANIMS[108] = STAGE_ANIMS[136] = STAGE_ANIMS[107]


def anim_frames(a):
    """(clip length in ms, [(ms, frame)]) of a STAGE_ANIMS entry: one loop, as OpenVIII
    plays it (first frame `skip`, or the turn-around of a back-and-forth one)."""
    frames = a.get("count") or a["cols"] * a["rows"]
    frames = min(frames, a["cols"] * a["rows"])
    skip = a.get("skip", 1)
    t_frame, pause = a.get("frame_ms", 100), a.get("pause_ms", 0)
    f, step = skip, 1
    keys, t, seen = [], 0, set()
    while (f, step) not in seen:
        seen.add((f, step))
        keys.append((t, f))
        t += t_frame + (pause if f <= skip else 0)
        f += step
        if a.get("reversible"):
            if f >= frames:
                f, step = frames - 1, -step
            if f < skip:
                f, step = skip + 1, -step
        elif f >= frames:
            f = skip
    return t, keys


def frame_cell(a, f):
    """(column, row) of frame f in an animation's grid."""
    if a.get("top_down"):
        return (f // a["rows"]) % a["cols"], f % a["rows"]
    return f % a["cols"], (f // a["cols"]) % a["rows"]


def _poly_normal(p):
    """Unit normal of an output polygon (corners in PS1 order), on its visible side."""
    n = np.cross(p[1] - p[0], p[2] - p[0])
    if len(p) == 4:
        n += np.cross(p[2] - p[3], p[1] - p[3])
    n = -n          # output winding is reversed (see battle.to_model)
    ln = np.linalg.norm(n)
    return n / ln if ln > 1e-9 else None


def _separated(a, b, eps):
    """True if convex 2D polygons a and b don't overlap by more than eps (separating axes)."""
    for poly in (a, b):
        k = len(poly)
        for i in range(k):
            e = poly[(i + 1) % k] - poly[i]
            ax = np.array([-e[1], e[0]])
            ln = np.hypot(*ax)
            if ln < 1e-9:
                continue
            ax /= ln
            pa, pb = a @ ax, b @ ax
            if pa.max() <= pb.min() + eps or pb.max() <= pa.min() + eps:
                return True
    return False


def decal_layers(polys, eps=1.0):
    """Polygons lying in the same plane as others and overlapping them (decals, shadows,
    patches over a floor) z-fight once the PS1's draw order is gone. Returns a layer per
    polygon: 0 for most, n for one lying over n-1 others; the bigger polygon of a pair is
    the one underneath."""
    layers = [0] * len(polys)
    info = []
    for i, p in enumerate(polys):
        n = _poly_normal(p)
        if n is None:
            info.append(None)
            continue
        info.append((n, float(n @ p.mean(0))))
    groups = {}
    for i, it in enumerate(info):
        if it is None:
            continue
        n, d = it
        groups.setdefault((tuple(np.round(n * 50).astype(int)), int(round(d / 2.0))), []).append(i)
    for members in groups.values():
        if len(members) < 2:
            continue
        n = info[members[0]][0]
        drop = int(np.argmax(np.abs(n)))
        keep = [a for a in range(3) if a != drop]
        p2 = [polys[i][:, keep] for i in members]
        # order corners around each polygon (quads are stored in Z order)
        p2 = [q if len(q) == 3 else q[[0, 1, 3, 2]] for q in p2]
        lo = np.array([q.min(0) for q in p2])
        hi = np.array([q.max(0) for q in p2])
        over = (lo[:, None, 0] < hi[None, :, 0] - eps) & (lo[None, :, 0] < hi[:, None, 0] - eps) & \
               (lo[:, None, 1] < hi[None, :, 1] - eps) & (lo[None, :, 1] < hi[:, None, 1] - eps)
        area = []
        for q in p2:
            x, y = q[:, 0], q[:, 1]
            area.append(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
        order = sorted(range(len(members)), key=lambda k: -area[k])
        for pos, a in enumerate(order):
            for b in order[:pos]:
                if over[a, b] and not _separated(p2[a], p2[b], eps):
                    layers[members[a]] = max(layers[members[a]], layers[members[b]] + 1)
    return layers


def build_model(name, st, scale=1.0 / UNITS_PER_METRE, decal_offset=4.0, number=None):
    """A static export.Model: one object per stage model, grouped ground/objects/sky.
    Overlapping coplanar polygons are lifted decal_offset units (~4 mm) per layer along
    their normal, so they don't z-fight.

    Each polygon's colour multiplies its texture (x colour / 128, so up to ~2x brighter).
    COLOR_0 has it capped at 1.0 (glTF requires 0..1); COLOR_1 has it at half scale,
    uncapped: texture x COLOR_1 x 2 is what the PS1 shows.
    number: the stage's number, for its texture animations (STAGE_ANIMS)."""
    from battle import TextureSet
    from psx import tpage_info
    tex = TextureSet([st.tim])
    anims = STAGE_ANIMS.get(number, [])
    materials, mat_of = [], {}
    records = []                    # (object name, corner positions, uv, material, colour)
    for g, models in enumerate(st.groups):
        for k, (verts, polys) in enumerate(models):
            oname = f"{GROUP_NAMES[g]}_{k:02d}"
            for idx, uvs, clut, tp, _hide, rgb, flags in polys:
                m, uv = tex.locate(tp, clut, uvs)
                blend = (tp >> 5) & 3 if flags & 2 else None
                moving = None
                page = (tpage_info(tp)[0] - st.tim.rect[0]) // 64
                us, vs = [u & 0xFF for u in uvs], [u >> 8 for u in uvs]
                for n, a in enumerate(anims):
                    x, y = a.get("x", 0), a.get("y", 0)
                    if a["kind"] == "uv" and page == a["page"] and x <= min(us) and max(us) <= x + a["w"] \
                            and y <= min(vs) and max(vs) <= y + a["h"]:
                        moving = n
                        break
                key = (m, blend, moving)
                if m >= 0 and key not in mat_of:
                    mat_of[key] = len(materials)
                    materials.append(dict(rgba=tex.images[m],
                                          suffix=BLEND_NAMES.get(blend, "") + (f"_anim{moving}" if moving is not None else ""),
                                          blend="mask" if blend is None else "add", anim=moving,
                                          image=mat_of.get((m, None, None), len(materials))))
                col = np.array(rgb, float) / 128.0          # PS1: texel * colour / 128
                records.append((oname, verts[list(idx)].astype(float), uv, mat_of.get(key, -1), col))
    layers = decal_layers([r[1] for r in records]) if decal_offset else [0] * len(records)
    objects = {}
    for (oname, p, uv, mi, col), layer in zip(records, layers):
        if layer:
            p = p + _poly_normal(p) * decal_offset * layer
        world = p * scale
        pr = objects.setdefault(oname, {}).setdefault(mi, dict(pos=[], uv=[], col=[], half=[]))
        tris = [(0, 1, 2)] if len(p) == 3 else [(0, 1, 2), (1, 3, 2)]
        for tri in tris:
            for c in (tri[0], tri[2], tri[1]):     # see battle.to_model: winding
                pr["pos"].append(world[c])
                pr["uv"].append(uv[c])
                pr["col"].append(np.append(np.minimum(col, 1.0), 1.0))
                pr["half"].append(np.append(col / 2, 1.0))
    meshes = []
    for oname, prims in objects.items():
        mesh = []
        for mi in sorted(prims):
            pr = prims[mi]
            pos = np.array(pr["pos"], np.float32)
            tris = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
            mesh.append(dict(material=mi, pos=pos, uv=np.array(pr["uv"], np.float32),
                             col=np.array(pr["col"], np.float32), col_half=np.array(pr["half"], np.float32),
                             tris=tris,
                             nrm=export.smooth_normals(pos, tris)))
        meshes.append((oname, mesh))
    # the first material using an image owns its PNG
    for i, m in enumerate(materials):
        if m["image"] >= len(materials) or m["image"] > i:
            m["image"] = i
    m = export.Model(name)
    m.meshes = meshes
    m.materials = materials
    m.extras = dict(decal_polygons=int(sum(1 for x in layers if x)))
    m.tex_anims = _texture_clips(anims, materials, st.tim)
    return m


def _texture_clips(anims, materials, tim):
    clips = []
    tw, th = tim.pixel_width, tim.height
    for n, a in enumerate(anims):
        ms, keys = anim_frames(a)
        c0, r0 = frame_cell(a, 0)
        if a["kind"] == "uv":
            offs = []
            for t, f in keys:
                c, r = frame_cell(a, f)
                offs.append((t, ((c - c0) * a["w"] / tw, (r - r0) * a["h"] / th)))
            tracks = [dict(material=k, keys=offs) for k, mat in enumerate(materials) if mat.get("anim") == n]
        else:
            x0, y0 = a["page"] * 128 + a.get("x", 0), a.get("y", 0)
            tracks = []
            for k, mat in enumerate(materials):
                base = mat["rgba"]
                frames = []
                for f in range(a["cols"] * a["rows"]):
                    c, r = frame_cell(a, f)
                    fr = base.copy()
                    fr[y0:y0 + a["h"], x0:x0 + a["w"]] = base[y0 + r * a["h"]:y0 + (r + 1) * a["h"],
                                                              x0 + c * a["w"]:x0 + (c + 1) * a["w"]]
                    frames.append(fr)
                tracks.append(dict(material=k, frames=frames, keys=[(t, f + 1) for t, f in keys]))
        if tracks:
            clips.append(dict(name=f"texture_{n:02d}", fps=1000, ticks=ms, tracks=tracks, realtime=True))
    return clips
