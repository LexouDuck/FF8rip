"""
FF8 world map: terrain (wmx.obj + texl.obj) and the small objects/vehicles of wmset.obj.

wmx.obj is 835 segments of 0x9000 bytes. Segments 0-767 are the 32 x 24 map, row by row
from the north-west corner; 768-834 are story variants that replace some of them (Esthar
uncloaked, the Gardens once they move, the missile base, the prison, the Lunar Cry crater).
A segment is a header (u32 group, 16 u32 block offsets) and 4 x 4 blocks of 2048 x 2048
units: u8 polygon, vertex and normal counts, a pad byte, 16-byte polygons
(3 vertex indices, 3 normal indices, 3 UVs, texture/CLUT nibbles, ground type, texture
flags, vertex flags), then 8-byte vertices and normals (x, height (down), y, pad).

Textures: ordinary ground uses one of texl.obj's 20 8-bit TIMs (256 x 256, the polygon's
high nibble); each 64 x 64 tile of a TIM has its own palette, and the low nibble is that
tile's number, so every TIM comes out as one PNG with each tile through its own palette.
Roads/rails (flag 0x20) and water (flag 0x40) use texture pages that wmset.obj loads at
fixed VRAM places: the road page at (832, 256) 4-bit, the water/beach page at (768, 384)
8-bit (the game animates the water palettes; the rip has the first frame).

Layout found with OpenVIII's world map module (Core/World) and the qhimm wiki pages
on wmx.obj and wmset.
"""
import struct

import numpy as np

import export
from psx import TIM

SEGMENT_SIZE = 0x9000
SEGMENT_COUNT = 835
MAP_W, MAP_H = 32, 24
BLOCK = 2048                         # units per block side; 4 x 4 blocks per segment
UNITS_PER_METRE = 2048               # 1 block = 1 m: the whole map is 128 m x 96 m
TEXL_SIZE = 0x12800
TEXL_COUNT = 20

FLAG_TRANSPARENT = 0x10
FLAG_ROAD = 0x20
FLAG_WATER = 0x40

# story variant segments -> (group name, map segment they replace)
def _variants():
    v = {}
    for base, first in ((373, 768), (405, 776), (437, 784), (469, 792), (501, 800), (533, 808), (565, 816)):
        for k in range(8):
            v[first + k] = ("Esthar", base + k)
    v.update({824: ("Trabia Garden", 149), 825: ("Trabia Garden", 150),
              826: ("Galbadia Garden", 267),
              827: ("Balamb Garden", 274), 828: ("Balamb Garden", 275),
              829: ("Missile Base", 327),
              830: ("Lunar Cry crater", 214), 831: ("Lunar Cry crater", 215),
              832: ("Lunar Cry crater", 246), 833: ("Lunar Cry crater", 247),
              834: ("D-District Prison", 361)})
    return v


VARIANTS = _variants()
VARIANT_NOTES = {
    "Esthar": "the Esthar region with the city still hidden (the main map shows it uncloaked)",
    "Trabia Garden": "Trabia Garden in its other state",
    "Galbadia Garden": "Galbadia Garden's site in its other state",
    "Balamb Garden": "Balamb Garden's site in its other state",
    "Missile Base": "the Missile Base in its other state",
    "Lunar Cry crater": "the Lunar Cry site in its other state",
    "D-District Prison": "the D-District Prison in its other state",
}


# --------------------------------------------------------------------------- parsing

def segment(data, index, base=0):
    """[(polygons, vertices, normals)] for the 16 blocks of a segment (None if the data
    is short, as in a --sample). polygons: list of 16-byte tuples."""
    b = base + index * SEGMENT_SIZE
    if b + SEGMENT_SIZE > len(data):
        return None
    offs = struct.unpack_from("<16I", data, b + 4)
    blocks = []
    for o in offs:
        p = b + o
        npoly, nvert, nnorm = data[p], data[p + 1], data[p + 2]
        p += 4
        polys = [data[p + 16 * k:p + 16 * k + 16] for k in range(npoly)]
        p += 16 * npoly
        verts = np.frombuffer(data, "<i2", nvert * 4, p).reshape(-1, 4)[:, :3].astype(float)
        p += 8 * nvert
        norms = np.frombuffer(data, "<i2", nnorm * 4, p).reshape(-1, 4)[:, :3].astype(float)
        blocks.append((polys, verts, norms))
    return blocks


def section_items(wmset, sec):
    """Offsets (absolute) of the items of wmset section sec (1-based)."""
    start = struct.unpack_from("<I", wmset, 4 * (sec - 1))[0]
    out, p = [], start
    while True:
        v = struct.unpack_from("<I", wmset, p)[0]
        if v == 0:
            return out
        out.append(start + v)
        p += 4


def _compose(tims, page_x, page_y, bpp, width, height):
    """RGBA image of a VRAM texture page as the given TIMs fill it, each through its own
    first palette."""
    ppw = {4: 4, 8: 2}[bpp]
    img = np.zeros((height, width, 4), np.uint8)
    for t in tims:
        x, y, w, h = t.rect
        px, py = (x - page_x) * ppw, y - page_y
        if px < 0 or py < 0 or px >= width or py >= height:
            continue
        rgba = t.rgba(0)
        hh, ww = min(h, height - py), min(rgba.shape[1], width - px)
        img[py:py + hh, px:px + ww] = rgba[:hh, :ww]
    return img


class Textures:
    """The world map's texture pages: ('texl', n), 'road', 'water'."""

    def __init__(self, texl, wmset):
        self.texl = []
        for i in range(TEXL_COUNT):
            try:
                self.texl.append(TIM(texl, i * TEXL_SIZE))
            except (ValueError, struct.error):
                self.texl.append(None)
        tims = []
        for sec in (38, 39):
            for off in section_items(wmset, sec):
                try:
                    tims.append(TIM(wmset, off))
                except (ValueError, struct.error):
                    pass
        self.road = _compose([t for t in tims if t.mode == 0], 832, 256, 4, 256, 256)
        self.water = _compose([t for t in tims if t.mode == 1], 768, 384, 8, 256, 128)
        self.images = {}

    def image(self, key):
        """RGBA of a page: ('texl', n) composed tile by tile, ('texl', n, clut) whole
        TIM through one palette, 'road', 'water'."""
        if key in self.images:
            return self.images[key]
        img = None
        if key == "road":
            img = self.road
        elif key == "water":
            img = self.water
        elif key[0] == "texl" and key[1] < len(self.texl) and self.texl[key[1]] is not None:
            t = self.texl[key[1]]
            if len(key) == 3:
                img = t.rgba(key[2])
            else:
                img = np.zeros((256, 256, 4), np.uint8)
                for tile in range(16):
                    ty, tx = divmod(tile, 4)
                    img[ty * 64:ty * 64 + 64, tx * 64:tx * 64 + 64] = \
                        t.rgba(tile)[ty * 64:ty * 64 + 64, tx * 64:tx * 64 + 64]
        self.images[key] = img
        return img

    @staticmethod
    def page_of(poly):
        """(page key, page height in pixels) for a polygon."""
        tpc, flags = poly[12], poly[14]
        if flags & FLAG_ROAD:           # roads also carry the water flag
            return "road", 256
        if flags & FLAG_WATER:
            return "water", 128
        tp, clut = tpc >> 4, tpc & 15
        us, vs = poly[6:12:2], poly[7:12:2]
        tile_u, tile_v = min(us) // 64, min(vs) // 64
        if tile_v * 4 + tile_u == clut and max(us) // 64 == tile_u and max(vs) // 64 == tile_v:
            return ("texl", tp), 256
        return ("texl", tp, clut), 256


# --------------------------------------------------------------------------- export

AXES = np.array([[1, 0, 0], [0, -1, 0], [0, 0, -1]], float)   # x east, height down, y -> Y up, north = -Z


def block_origin(seg_slot, n):
    """World position (raw units) of block n of the segment shown at map slot seg_slot."""
    row, col = divmod(seg_slot, MAP_W)
    return np.array([BLOCK * 4 * col + BLOCK * (n % 4), 0.0, -(BLOCK * 4 * row + BLOCK * (n // 4))])


def build_model(name, wmx, tex, segments, scale=1.0 / UNITS_PER_METRE, per_segment=True):
    """A static export.Model of the given segments: [(wmx segment index, map slot)].
    One object per segment (seg_NNN) or per 4 x 4-segment area."""
    materials, mat_of = [], {}
    objects = {}
    missing = 0
    for index, slot in segments:
        blocks = segment(wmx, index)
        if blocks is None:
            missing += 1
            continue
        oname = f"seg_{index:03d}" if per_segment else f"area_{slot // MAP_W // 4:02d}_{slot % MAP_W // 4:02d}"
        for n, (polys, verts, norms) in enumerate(blocks):
            origin = block_origin(slot, n)
            for q in polys:
                f, nn = q[0:3], q[3:6]
                if max(f) >= len(verts):
                    continue
                key, height = Textures.page_of(q)
                trans = bool(q[14] & FLAG_TRANSPARENT)
                mk = (key, trans)
                if mk not in mat_of:
                    img = tex.image(key)
                    if img is None:
                        mat_of[mk] = -1
                    else:
                        mat_of[mk] = len(materials)
                        same = mat_of.get((key, not trans), -1)
                        materials.append(dict(rgba=img, blend="add" if trans else "mask",
                                              suffix="_half" if trans else "",
                                              image=same if same >= 0 else len(materials)))
                mi = mat_of[mk]
                p = (verts[list(f)] + origin) @ AXES.T * scale
                uv = np.array([(q[6 + 2 * c] + 0.5) / 256.0 for c in range(3)]), \
                    np.array([(q[7 + 2 * c] + 0.5) / height for c in range(3)])
                uv = np.stack(uv, axis=1)
                face = np.cross(p[2] - p[0], p[1] - p[0])      # winding as written below
                face = face / max(np.linalg.norm(face), 1e-12) if np.linalg.norm(face) > 0 else np.array([0.0, 1.0, 0.0])
                nm = np.tile(face, (3, 1))
                if max(nn) < len(norms):
                    gn = norms[list(nn)] @ AXES.T
                    ln = np.linalg.norm(gn, axis=1)
                    ok = ln > 0                 # some of the game's normals are (0, 0, 0)
                    nm[ok] = gn[ok] / ln[ok, None]
                pr = objects.setdefault(oname, {}).setdefault(mi, dict(pos=[], uv=[], nrm=[]))
                for c in (0, 2, 1):     # see battle.to_model: winding
                    pr["pos"].append(p[c])
                    pr["uv"].append(uv[c])
                    pr["nrm"].append(nm[c])
    meshes = []
    for oname in sorted(objects):
        mesh = []
        for mi in sorted(objects[oname]):
            pr = objects[oname][mi]
            rows = np.hstack([np.array(pr["pos"], np.float32), np.array(pr["uv"], np.float32),
                              np.array(pr["nrm"], np.float32)])
            # corners shared by neighbouring polygons become one vertex
            rows, inv = np.unique(rows, axis=0, return_inverse=True)
            mesh.append(dict(material=mi, pos=rows[:, 0:3].copy(), uv=rows[:, 3:5].copy(),
                             nrm=rows[:, 5:8].copy(),
                             tris=inv.reshape(-1, 3).astype(np.uint32)))
        meshes.append((oname, mesh))
    for i, m in enumerate(materials):
        if m["image"] > i:
            m["image"] = i
    m = export.Model(name)
    m.meshes = meshes
    m.materials = materials
    m.extras = dict(segments=len(segments) - missing, missing_segments=missing)
    return m


def main_segments():
    return [(i, i) for i in range(MAP_W * MAP_H)]


def variant_groups():
    """{group name: [(wmx segment index, map slot)]}"""
    out = {}
    for index, (group, slot) in sorted(VARIANTS.items()):
        out.setdefault(group, []).append((index, slot))
    return out


# --------------------------------------------------------------------------- wmset objects

OBJECT_NAMES = [
    "Balamb Garden", "Balamb Garden (ring)", "Train A (locomotive)", "Train A (car)",
    "Train B (locomotive)", "Train B (car)", "Train C (locomotive)", "Train C (car)",
    "Train C (car 2)", "Car 1", "Car 2", "Car 3", "Object 12", "Object 13",
    "Ship", "Galbadia Garden", "Galbadia Garden (ring)", "Car 4", "Car 5", "Car 6", "Car 7",
    "Car 8", "Car 9", "Car 10", "White SeeD ship", "Lunatic Pandora", "Lunatic Pandora 2",
    "Lunatic Pandora (inside)", "Ultimecia gate", "Ultimecia barrier", "Cactuar",
    "Road blockade", "Ultimecia barrier 2",
]


def objects(wmset):
    """The world map's objects and vehicles (wmset section 16, textures in section 42,
    the n-th TIM going with the n-th model): list of (verts, polys, tim, tpage) with
    polys = [(vertex indices, uv words, clut word, semi-transparent)]."""
    tims = []
    for off in section_items(wmset, 42):
        try:
            tims.append(TIM(wmset, off))
        except (ValueError, struct.error):
            tims.append(None)
    out = []
    for i, p in enumerate(section_items(wmset, 16)):
        ntri, nquad, tpage, nvert = struct.unpack_from("<4H", wmset, p)
        p += 8
        polys = []
        for _ in range(ntri):
            a, b, c, semi, ua, va, ub, vb, uc, vc, clut = struct.unpack_from("<10BH", wmset, p)
            polys.append(((a, b, c), (ua | va << 8, ub | vb << 8, uc | vc << 8), clut, bool(semi)))
            p += 12
        for _ in range(nquad):
            a, b, c, d, ua, va, ub, vb, uc, vc, ud, vd, clut, semi, _unk = struct.unpack_from("<12BH2B", wmset, p)
            polys.append(((a, b, c, d), (ua | va << 8, ub | vb << 8, uc | vc << 8, ud | vd << 8), clut, bool(semi)))
            p += 16
        verts = np.frombuffer(wmset, "<i2", nvert * 4, p).reshape(-1, 4)[:, :3].astype(float)
        out.append((verts, polys, tims[i] if i < len(tims) else None, tpage))
    return out


def build_object(name, obj, scale=1.0 / UNITS_PER_METRE):
    """A static export.Model of a wmset object, one textured mesh."""
    from battle import TextureSet
    verts, polys, tim, tpage = obj
    tex = TextureSet([tim] if tim is not None else [])
    materials, mat_of, prims = [], {}, {}
    for idx, uvs, clut, semi in polys:
        if max(idx) >= len(verts):
            continue
        m, uv = tex.locate(tpage, clut, uvs)
        key = (m, semi)
        if m >= 0 and key not in mat_of:
            mat_of[key] = len(materials)
            materials.append(dict(rgba=tex.images[m], blend="add" if semi else "mask",
                                  suffix="_half" if semi else "", image=mat_of.get((m, not semi), len(materials))))
        mi = mat_of.get(key, -1)
        p = verts[list(idx)] @ AXES.T * scale
        pr = prims.setdefault(mi, dict(pos=[], uv=[]))
        for tri in ([(0, 1, 2)] if len(idx) == 3 else [(0, 1, 2), (1, 3, 2)]):
            for c in (tri[0], tri[2], tri[1]):
                pr["pos"].append(p[c])
                pr["uv"].append(uv[c])
    mesh = []
    for mi in sorted(prims):
        pos = np.array(prims[mi]["pos"], np.float32)
        tris = np.arange(len(pos), dtype=np.uint32).reshape(-1, 3)
        mesh.append(dict(material=mi, pos=pos, uv=np.array(prims[mi]["uv"], np.float32), tris=tris,
                         nrm=export.smooth_normals(pos, tris)))
    m = export.Model(name)
    m.meshes = [("object", mesh)]
    m.materials = materials
    return m
