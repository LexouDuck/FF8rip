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
GROUP_NAMES = ("ground", "objects_1", "objects_2", "sky")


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


def build_model(name, st, scale=1.0 / UNITS_PER_METRE):
    """A static export.Model: one object per stage model, grouped ground/objects/sky."""
    from battle import TextureSet
    tex = TextureSet([st.tim])
    materials, mat_of = [], {}
    meshes = []
    for g, models in enumerate(st.groups):
        for k, (verts, polys) in enumerate(models):
            world = verts * scale
            prims = {}
            for idx, uvs, clut, tp, _hide, rgb, flags in polys:
                m, uv = tex.locate(tp, clut, uvs)
                blend = (tp >> 5) & 3 if flags & 2 else None
                key = (m, blend)
                if m >= 0 and key not in mat_of:
                    mat_of[key] = len(materials)
                    materials.append(dict(rgba=tex.images[m], suffix=BLEND_NAMES.get(blend, ""),
                                          blend="mask" if blend is None else "add",
                                          image=mat_of.get((m, None), len(materials))))
                mi = mat_of.get(key, -1)
                pr = prims.setdefault(mi, dict(pos=[], uv=[], col=[]))
                col = np.minimum(np.array(rgb, float) / 128.0, 1.0)
                tris = [(0, 1, 2)] if len(idx) == 3 else [(0, 1, 2), (1, 3, 2)]
                for tri in tris:
                    for c in (tri[0], tri[2], tri[1]):     # see battle.to_model: winding
                        pr["pos"].append(world[idx[c]])
                        pr["uv"].append(uv[c])
                        pr["col"].append(np.append(col, 1.0))
            mesh = []
            for mi in sorted(prims):
                pr = prims[mi]
                pos = np.array(pr["pos"], np.float32)
                tris = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
                mesh.append(dict(material=mi, pos=pos, uv=np.array(pr["uv"], np.float32),
                                 col=np.array(pr["col"], np.float32), tris=tris,
                                 nrm=export.smooth_normals(pos, tris)))
            if mesh:
                meshes.append((f"{GROUP_NAMES[g]}_{k:02d}", mesh))
    # the first material using an image owns its PNG
    for i, m in enumerate(materials):
        if m["image"] >= len(materials) or m["image"] > i:
            m["image"] = i
    m = export.Model(name)
    m.meshes = meshes
    m.materials = materials
    return m
