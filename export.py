"""
The model the builders (battle.py, field.py, stage.py, world.py) fill in, and its conversion
to a riplib.model.Model (to_model), which riplib.export writes, all formats sharing the same
PNG textures (no embedded images anywhere, as The Models Resource requires):

  <name>.gltf + <name>.bin   glTF 2.0, skinned mesh + every animation as its own clip
  <name>.dae                 COLLADA 1.4.1, skinned mesh + all clips on one timeline, with
                             <animation_clip> ranges
  <name>.obj + <name>.mtl    static mesh in the bind pose
  <name>_texNN.png           textures

The input is a format-neutral Model (see the class below) already in output space:
Y up, metres, right-handed, facing +Z.
"""
import math
import os

import numpy as np

from riplib import export as rexport
from riplib import model as rm

GENERATOR = "ff8rip"

# Texture animations (flipbooks become a sheet of frames the UVs scroll through; clips that
# shift UVs, which glTF holds as KHR_texture_transform offsets driven by
# KHR_animation_pointer). Off (--no-tex-anims): every texture as it is at rest.
TEXTURE_ANIMATIONS = True


# --------------------------------------------------------------------------- maths

def qmul(a, b):
    """Hamilton product of (..., 4) quaternions stored w, x, y, z."""
    aw, ax, ay, az = np.moveaxis(np.asarray(a, float), -1, 0)
    bw, bx, by, bz = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz,
                     aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw], axis=-1)


def quat_to_mat(q):
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_to_quat(m):
    """3x3 rotation matrices (..., 3, 3) -> quaternions (..., 4) w, x, y, z."""
    m = np.asarray(m, float)
    shp = m.shape[:-2]
    m = m.reshape(-1, 3, 3)
    q = np.empty((len(m), 4))
    for i, r in enumerate(m):
        tr = r[0, 0] + r[1, 1] + r[2, 2]
        if tr > 0:
            s = math.sqrt(tr + 1.0) * 2
            q[i] = [0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s]
        elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
            s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
            q[i] = [(r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s]
        elif r[1, 1] > r[2, 2]:
            s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
            q[i] = [(r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s]
        else:
            s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
            q[i] = [(r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s]
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    return q.reshape(shp + (4,))


def trs(t, q):
    m = np.eye(4)
    m[:3, :3] = quat_to_mat(q)
    m[:3, 3] = t
    return m


# --------------------------------------------------------------------------- model

class Model:
    """A model ready for export.

    meshes:    list of (object name, prims). A prim is a dict with
                 material: index into materials (-1 = untextured)
                 pos (N,3) float32 bind-pose positions, uv (N,2) in 0..1 (v down, glTF style),
                 nrm (N,3), tris (T,3) uint32, joint (N,) uint16 if skinned,
                 col (N,4) float32 0..1 vertex colours (optional),
                 col_half (N,4) float32: the same at half scale, for colours that can
                 exceed 1.0 (PS1 colours brighten up to 2x); written as COLOR_1 (optional)
    materials: list of dicts: rgba (H,W,4) uint8 or None, blend ("opaque", "mask", "blend",
               "add"...; informative, OBJ/DAE can't express it), name suffix (optional)
    parents:   bone parents (-1 for roots); None for a static model
    bind_t/bind_q: (B,3)/(B,4 w,x,y,z) local bind transforms of the bones
    anims:     list of dicts: name, fps, t (F,B,3), q (F,B,4) local transforms per frame
    tex_anims: texture animations (glTF only), list of dicts: name, fps, ticks (clip
               length), tracks: one per animated material, either
                 dict(material=m, frames=[rgba...], keys=[(tick, frame)...]): a flipbook,
                   frame 0 being the material's own picture and k its frames[k - 1] (the
                   same size): how the PS1 repaints part of a texture in VRAM (blinking
                   eyes...), which every face on that texture sees;
                 dict(material=m, keys=[(tick, (du, dv))...]): a UV offset (in 0..1
                   units) of every face of the material (scrolling water...).
               Each key holds until the next one; the clip loops.
    """

    def __init__(self, name):
        self.name = name
        self.meshes = []
        self.materials = []
        self.parents = None
        self.bone_names = None
        self.bind_t = None
        self.bind_q = None
        self.anims = []
        self.tex_anims = []
        self.extras = {}

    @property
    def skinned(self):
        return self.parents is not None

    def bind_world(self):
        n = len(self.parents)
        out = [None] * n

        def get(b):
            if out[b] is None:
                local = trs(self.bind_t[b], self.bind_q[b])
                p = self.parents[b]
                out[b] = local if p < 0 else get(p) @ local
            return out[b]

        for b in range(n):
            get(b)
        return out

    def material_name(self, m):
        if m < 0:
            return "untextured"
        suffix = self.materials[m].get("suffix", "")
        return f"mat{m:02d}{suffix}"

    def texture_file(self, m):
        """PNG of material m; materials can share one (key "image": the material whose
        picture they use). PNGs are numbered 00, 01... in material order."""
        owners = sorted({self.materials[k].get("image", k) for k in range(len(self.materials))})
        return f"{self.name}_tex{owners.index(self.materials[m].get('image', m)):02d}.png"

    def used_materials(self):
        return sorted({p["material"] for _n, prims in self.meshes for p in prims})


def smooth_normals(pos, tris, keys=None):
    """Area-weighted vertex normals. keys (N,) groups vertices that share a normal
    (same position on the same bone, different UVs)."""
    pos = np.asarray(pos, float)
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    fn = np.cross(pos[tris[:, 1]] - pos[tris[:, 0]], pos[tris[:, 2]] - pos[tris[:, 0]])
    acc = np.zeros_like(pos)
    for k in range(3):
        np.add.at(acc, tris[:, k], fn)
    if keys is not None:
        keys = np.asarray(keys)
        uniq, inv = np.unique(keys, return_inverse=True)
        g = np.zeros((len(uniq), 3))
        np.add.at(g, inv, acc)
        acc = g[inv]
    ln = np.linalg.norm(acc, axis=1, keepdims=True)
    out = np.where(ln > 1e-12, acc / np.maximum(ln, 1e-12), np.array([0.0, 1.0, 0.0]))
    return out.astype(np.float32)


# --------------------------------------------------------------------------- riplib model

def _xyzw(q):
    return np.asarray(q, float)[..., [1, 2, 3, 0]]


def _flipbook_sheets(model, used):
    """For flipbook texture animations: per picture (material index owning it), the picture
    with every frame its flipbooks show stacked under it: {src: dict(stack, row_of)}."""
    stacks = {}
    for a in model.tex_anims:
        for tr in a["tracks"]:
            m = tr.get("material")
            if "frames" not in tr or m not in used or m < 0:
                continue
            src = model.materials[m].get("image", m)
            base = model.materials[src]["rgba"]
            fb = stacks.setdefault(src, dict(stack=[base], seen={base.tobytes(): 0}, row_of={}))
            rows = [0]
            for f in tr["frames"]:
                key = f.tobytes()
                if key not in fb["seen"]:
                    fb["seen"][key] = len(fb["stack"])
                    fb["stack"].append(f)
                rows.append(fb["seen"][key])
            fb["row_of"][id(tr)] = rows
            fb.setdefault("materials", set()).add(m)
    return {src: fb for src, fb in stacks.items() if len(fb["stack"]) > 1}


def to_model(model, tex_anims=None):
    """The riplib.model.Model of an export.Model, which riplib.export writes in every format.
    tex_anims: build the texture animations (flipbooks become a sheet of frames the UVs
    scroll through); default TEXTURE_ANIMATIONS."""
    if tex_anims is None:
        tex_anims = TEXTURE_ANIMATIONS
    out = rm.Model(model.name, source="Final Fantasy VIII (PS1)", generator=GENERATOR, extras=model.extras)
    used = model.used_materials()
    sheets = _flipbook_sheets(model, set(used)) if tex_anims else {}
    images = {}

    def sheet_of(m):
        """The flipbook sheet material m shows (only the materials the flipbooks animate:
        the others sharing the picture keep it as it is), or None."""
        src = model.materials[m].get("image", m)
        return sheets[src] if src in sheets and m in sheets[src]["materials"] else None

    def image(m):
        src = model.materials[m].get("image", m)
        key = (src, sheet_of(m) is not None)
        if key not in images:
            if key[1]:
                fn = model.texture_file(src)[:-4] + "_anim.png"
                images[key] = rm.Image(fn[:-4], np.concatenate(sheets[src]["stack"]))
            else:
                fn = model.texture_file(m)
                images[key] = rm.Image(fn[:-4], model.materials[src]["rgba"])
        return images[key]

    mats = {}
    for m in used:
        if m < 0:
            mats[m] = out.add_material(rm.Material(model.material_name(m), color=(0.5, 0.5, 0.5, 1.0)))
            continue
        info = model.materials[m]
        blend = info.get("blend", "mask")
        mats[m] = out.add_material(rm.Material(
            model.material_name(m), rm.Texture(image(m), wrap="clamp", filter="nearest"),
            alpha_mode="MASK" if blend in ("opaque", "mask") else "BLEND",
            double_sided=bool(info.get("double_sided")),
            blend=blend if blend not in ("opaque", "mask") else None))
    skin = None
    if model.skinned:
        nb = len(model.parents)
        names = model.bone_names or [f"bone_{b:02d}" for b in range(nb)]
        skin = out.add_skeleton(names, model.parents, model.bind_t, _xyzw(model.bind_q))
        skin.inverse_bind = np.array([np.linalg.inv(w) for w in model.bind_world()])
    for oname, prims in model.meshes:
        rp = []
        for prm in prims:
            if not len(prm["tris"]):
                continue
            m = prm["material"]
            uv = None
            if m >= 0:
                uv = np.array(prm["uv"], np.float32)
                if sheet_of(m) is not None:             # the rest frame is the sheet's top
                    uv[:, 1] /= len(sheet_of(m)["stack"])
            rp.append(rm.Primitive(mats[m], prm["pos"], prm["tris"], nrm=prm["nrm"], uv=uv,
                                   col=prm.get("col"), col1=prm.get("col_half"),
                                   joint=prm["joint"] if model.skinned else None))
        if rp:
            out.add_mesh(rm.Mesh(oname, rp), skin=skin)
    for a in model.anims:
        F = len(a["t"])
        # every frame is shown for one tick: the clip lasts F/fps, the last frame held
        times = np.arange(F + 1, dtype=np.float32) / a["fps"]
        t = np.concatenate([a["t"], a["t"][-1:]])
        q = _xyzw(np.concatenate([a["q"], a["q"][-1:]]))
        chans = []
        for b in range(len(model.parents)):
            if a.get("animated_t") is None or a["animated_t"][b]:
                chans.append(rm.Channel(skin.joints[b], "translation", times, t[:, b]))
            chans.append(rm.Channel(skin.joints[b], "rotation", times, q[:, b]))
        out.animations.append(rm.Animation(a["name"], chans, fps=a["fps"], frames=F))
    if tex_anims:
        for a in model.tex_anims:
            chans = []
            for tr in a["tracks"]:
                m = tr["material"]
                if m not in mats or m < 0:
                    continue
                src = model.materials[m].get("image", m)
                if "frames" in tr and sheet_of(m) is None:
                    continue
                keys = sorted(tr["keys"])
                if not keys or keys[0][0] > 0:
                    keys.insert(0, (0, 0 if "frames" in tr else (0.0, 0.0)))
                keys.append((a["ticks"], keys[-1][1]))          # hold the last key to the end
                times = np.array([k[0] / a["fps"] for k in keys], np.float32)
                if "frames" in tr:
                    rows = len(sheets[src]["stack"])
                    row_of = sheets[src]["row_of"][id(tr)]
                    offs = np.array([[0.0, row_of[k[1]] / rows] for k in keys], np.float32)
                else:
                    offs = np.array([k[1] for k in keys], np.float32)
                chans.append(rm.Channel(mats[m], "uv_offset", times, offs, "STEP"))
            if chans:
                if a.get("realtime"):           # ticks of a clock, not frames: --fps leaves it alone
                    out.animations.append(rm.Animation(a["name"], chans))
                else:
                    out.animations.append(rm.Animation(a["name"], chans, fps=a["fps"], frames=a["ticks"]))
    return out


def write_all(folder, model, formats=("gltf",), blend=None, adjust=None, gltf_tex_anims=False):
    """Write model (an export.Model) in each format, with its textures, through riplib.
    blend: a riplib.blend.BlendJobs, for the blend format; adjust(riplib model): applies the
    command line's options (riplib.cli.adjust); gltf_tex_anims: the texture animations in the
    .gltf / .glb too (--gltf-tex-anims; the .blend has them anyway, unless
    TEXTURE_ANIMATIONS is off). Returns the riplib model written."""
    os.makedirs(folder, exist_ok=True)
    for fn in os.listdir(folder):       # PNGs left by an earlier run would linger
        if fn.startswith(f"{model.name}_tex") and fn.endswith(".png"):
            os.remove(os.path.join(folder, fn))
    adjust = adjust or (lambda m: m)
    # without texture animations in them, the files show the plain textures, not frame sheets
    out = adjust(to_model(model, TEXTURE_ANIMATIONS and gltf_tex_anims))
    files = [f for f in formats if f != "blend"]
    rexport.write_model(folder, out, files, tex_anims=gltf_tex_anims)
    if "blend" in formats:
        animated = out if gltf_tex_anims or not TEXTURE_ANIMATIONS else adjust(to_model(model, True))
        rexport.write_model(folder, animated, ["blend"], tex_anims=gltf_tex_anims, blend=blend,
                            blend_tex_anims=True)
    return out
