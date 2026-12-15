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


def build_model(name, st, scale=1.0 / UNITS_PER_METRE, decal_offset=4.0):
    """A static export.Model: one object per stage model, grouped ground/objects/sky.
    Overlapping coplanar polygons are lifted decal_offset units (~4 mm) per layer along
    their normal, so they don't z-fight.

    Each polygon's colour multiplies its texture (x colour / 128, so up to ~2x brighter).
    COLOR_0 has it capped at 1.0 (glTF requires 0..1); COLOR_1 has it at half scale,
    uncapped: texture x COLOR_1 x 2 is what the PS1 shows."""
    from battle import TextureSet
    tex = TextureSet([st.tim])
    materials, mat_of = [], {}
    records = []                    # (object name, corner positions, uv, material, colour)
    for g, models in enumerate(st.groups):
        for k, (verts, polys) in enumerate(models):
            oname = f"{GROUP_NAMES[g]}_{k:02d}"
            for idx, uvs, clut, tp, _hide, rgb, flags in polys:
                m, uv = tex.locate(tp, clut, uvs)
                blend = (tp >> 5) & 3 if flags & 2 else None
                key = (m, blend)
                if m >= 0 and key not in mat_of:
                    mat_of[key] = len(materials)
                    materials.append(dict(rgba=tex.images[m], suffix=BLEND_NAMES.get(blend, ""),
                                          blend="mask" if blend is None else "add",
                                          image=mat_of.get((m, None), len(materials))))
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
    return m
