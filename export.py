"""
Writers for the three output formats, all sharing the same PNG textures (no embedded
images anywhere, as The Models Resource requires):

  <name>.gltf + <name>.bin   glTF 2.0, skinned mesh + every animation as its own clip
  <name>.dae                 COLLADA 1.4.1, skinned mesh + all clips on one timeline, with
                             <animation_clip> ranges
  <name>.obj + <name>.mtl    static mesh in the bind pose
  <name>_texNN.png           textures

The input is a format-neutral Model (see the class below) already in output space:
Y up, metres, right-handed, facing +Z.
"""
import json
import math
import os
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image

GENERATOR = "ff8rip"
UNLIT = "KHR_materials_unlit"
TEXTURE_TRANSFORM = "KHR_texture_transform"
ANIMATION_POINTER = "KHR_animation_pointer"

# glTF texture animations (KHR_texture_transform offsets driven by KHR_animation_pointer).
# Off = "Blender-safe" output: every texture as it is at rest, no extra extensions.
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


# --------------------------------------------------------------------------- PNG

def write_textures(folder, model):
    used = [m for m in model.used_materials() if m >= 0]
    written = set()
    for m in used:
        fn = model.texture_file(m)
        if fn in written:
            continue
        written.add(fn)
        src = model.materials[m].get("image", m)
        Image.fromarray(model.materials[src]["rgba"], "RGBA").save(os.path.join(folder, fn))
    return used


# --------------------------------------------------------------------------- glTF

class _Buf:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def view(self, raw, target=None):
        while len(self.data) % 4:
            self.data.append(0)
        v = dict(buffer=0, byteOffset=len(self.data), byteLength=len(raw))
        if target:
            v["target"] = target
        self.data += raw
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, arr, ctype, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = dict(bufferView=self.view(arr.tobytes(), target), componentType=ctype,
                 count=int(arr.shape[0]), type=typ)
        if minmax:
            flat = arr.reshape(arr.shape[0], -1)
            a["min"] = [float(x) for x in flat.min(axis=0)]
            a["max"] = [float(x) for x in flat.max(axis=0)]
        self.accessors.append(a)
        return len(self.accessors) - 1


def _gl_material(model, m):
    name = model.material_name(m)
    if m < 0:
        return dict(name=name, pbrMetallicRoughness=dict(baseColorFactor=[0.5, 0.5, 0.5, 1.0],
                                                         metallicFactor=0.0, roughnessFactor=1.0),
                    extensions={UNLIT: {}})
    blend = model.materials[m].get("blend", "mask")
    mat = dict(name=name, pbrMetallicRoughness=dict(metallicFactor=0.0, roughnessFactor=1.0),
               extensions={UNLIT: {}})
    if blend in ("opaque", "mask"):
        mat.update(alphaMode="MASK", alphaCutoff=0.5)
    else:
        mat["alphaMode"] = "BLEND"
    if model.materials[m].get("double_sided"):
        mat["doubleSided"] = True
    return mat


def write_gltf(folder, model):
    """<name>.gltf + <name>.bin; textures are referenced as the PNGs beside them."""
    name = model.name
    buf = _Buf()
    nodes = [dict(name=name, children=[])]
    scene_nodes = [0]
    joint_nodes = []
    skins = []
    if model.skinned:
        nb = len(model.parents)
        for b in range(nb):
            bn = model.bone_names[b] if model.bone_names else f"bone_{b:02d}"
            nodes.append(dict(name=bn,
                              translation=[float(x) for x in model.bind_t[b]],
                              rotation=[float(x) for x in np.asarray(model.bind_q[b])[[1, 2, 3, 0]]]))
            joint_nodes.append(len(nodes) - 1)
        for b, p in enumerate(model.parents):
            if p < 0:
                nodes[0]["children"].append(joint_nodes[b])
            else:
                nodes[joint_nodes[p]].setdefault("children", []).append(joint_nodes[b])
        ibm = np.array([np.linalg.inv(m).T for m in model.bind_world()], np.float32)
        skins.append(dict(name=f"{name}_skin", joints=joint_nodes,
                          inverseBindMatrices=buf.accessor(ibm.reshape(nb, 16), 5126, "MAT4"),
                          skeleton=0))

    flip = _flipbooks(folder, model) if TEXTURE_ANIMATIONS else {}
    shifted = ({tr["material"] for a in model.tex_anims for tr in a["tracks"] if "frames" not in tr}
               if TEXTURE_ANIMATIONS else set())
    images, gl_textures, materials, mat_index, tex_of = [], [], [], {}, {}
    for m in model.used_materials():
        if m >= 0:
            uri = flip[m]["uri"] if m in flip else model.texture_file(m)
            if uri not in tex_of:
                images.append(dict(name=uri[:-4], uri=uri))
                gl_textures.append(dict(sampler=0, source=len(images) - 1))
                tex_of[uri] = len(gl_textures) - 1
        mat = _gl_material(model, m)
        if m >= 0:
            info = dict(index=tex_of[uri])
            if m in flip or m in shifted:
                info["extensions"] = {TEXTURE_TRANSFORM: dict(offset=[0.0, 0.0])}
            mat["pbrMetallicRoughness"]["baseColorTexture"] = info
        materials.append(mat)
        mat_index[m] = len(materials) - 1

    meshes = []
    for oname, prims in model.meshes:
        primitives = []
        for prm in prims:
            if not len(prm["tris"]):
                continue
            n = len(prm["pos"])
            attrs = dict(POSITION=buf.accessor(np.asarray(prm["pos"], np.float32), 5126, "VEC3", 34962, True),
                         NORMAL=buf.accessor(np.asarray(prm["nrm"], np.float32), 5126, "VEC3", 34962))
            if prm["material"] >= 0:
                uv = np.array(prm["uv"], np.float32)
                if prm["material"] in flip:         # the rest frame is the stack's top
                    uv[:, 1] /= flip[prm["material"]]["rows"]
                attrs["TEXCOORD_0"] = buf.accessor(uv, 5126, "VEC2", 34962)
            if prm.get("col") is not None:
                attrs["COLOR_0"] = buf.accessor(np.asarray(prm["col"], np.float32), 5126, "VEC4", 34962)
            if prm.get("col_half") is not None:
                attrs["COLOR_1"] = buf.accessor(np.asarray(prm["col_half"], np.float32), 5126, "VEC4", 34962)
            if model.skinned:
                joints = np.zeros((n, 4), np.uint16)
                joints[:, 0] = prm["joint"]
                weights = np.zeros((n, 4), np.float32)
                weights[:, 0] = 1.0
                attrs["JOINTS_0"] = buf.accessor(joints, 5123, "VEC4", 34962)
                attrs["WEIGHTS_0"] = buf.accessor(weights, 5126, "VEC4", 34962)
            primitives.append(dict(attributes=attrs, material=mat_index[prm["material"]],
                                   indices=buf.accessor(np.asarray(prm["tris"], np.uint32).reshape(-1),
                                                        5125, "SCALAR", 34963)))
        if not primitives:
            continue
        meshes.append(dict(name=oname, primitives=primitives))
        node = dict(name=oname, mesh=len(meshes) - 1)
        if model.skinned:
            node["skin"] = 0
            nodes.append(node)
            scene_nodes.append(len(nodes) - 1)   # skinned meshes sit at the scene root
        else:
            nodes.append(node)
            nodes[0]["children"].append(len(nodes) - 1)

    gl_anims = []
    for a in model.anims:
        F = len(a["t"])
        # every frame is shown for one tick: the clip lasts F/fps, the last frame held
        times = np.arange(F + 1, dtype=np.float32) / a["fps"]
        t = np.concatenate([a["t"], a["t"][-1:]])
        q = np.concatenate([a["q"], a["q"][-1:]])
        tin = buf.accessor(times, 5126, "SCALAR", None, True)
        samplers, channels = [], []
        for b in range(len(model.parents)):
            if a.get("animated_t") is None or a["animated_t"][b]:
                out = buf.accessor(t[:, b].astype(np.float32), 5126, "VEC3")
                samplers.append(dict(input=tin, output=out, interpolation="LINEAR"))
                channels.append(dict(sampler=len(samplers) - 1,
                                     target=dict(node=joint_nodes[b], path="translation")))
            out = buf.accessor(q[:, b][:, [1, 2, 3, 0]].astype(np.float32), 5126, "VEC4")
            samplers.append(dict(input=tin, output=out, interpolation="LINEAR"))
            channels.append(dict(sampler=len(samplers) - 1, target=dict(node=joint_nodes[b], path="rotation")))
        gl_anims.append(dict(name=a["name"], samplers=samplers, channels=channels,
                             extras=dict(fps=a["fps"], frames=F)))

    for a in model.tex_anims if TEXTURE_ANIMATIONS else ():
        samplers, channels = [], []
        for tr in a["tracks"]:
            m = tr["material"]
            if m not in mat_index or (m not in flip and m not in shifted):
                continue
            keys = sorted(tr["keys"])
            if not keys or keys[0][0] > 0:
                keys.insert(0, (0, 0 if "frames" in tr else (0.0, 0.0)))
            keys.append((a["ticks"], keys[-1][1]))          # hold the last key to the end
            times = np.array([k[0] / a["fps"] for k in keys], np.float32)
            if "frames" in tr:
                rows = flip[m]["rows"]
                row_of = flip[m]["row_of"][id(tr)]
                offs = np.array([[0.0, row_of[k[1]] / rows] for k in keys], np.float32)
            else:
                offs = np.array([k[1] for k in keys], np.float32)
            samplers.append(dict(input=buf.accessor(times, 5126, "SCALAR", None, True),
                                 output=buf.accessor(offs, 5126, "VEC2"), interpolation="STEP"))
            ptr = (f"/materials/{mat_index[m]}/pbrMetallicRoughness/baseColorTexture/"
                   f"extensions/{TEXTURE_TRANSFORM}/offset")
            channels.append(dict(sampler=len(samplers) - 1,
                                 target=dict(path="pointer", extensions={ANIMATION_POINTER: dict(pointer=ptr)})))
        if channels:
            gl_anims.append(dict(name=a["name"], samplers=samplers, channels=channels,
                                 extras=dict(fps=a["fps"], frames=a["ticks"], texture_animation=True)))

    gltf = dict(asset=dict(version="2.0", generator=GENERATOR),
                scene=0, scenes=[dict(name=name, nodes=scene_nodes)],
                nodes=nodes, meshes=meshes, materials=materials,
                bufferViews=buf.views, accessors=buf.accessors)
    if skins:
        gltf["skins"] = skins
    if images:
        gltf.update(images=images, textures=gl_textures,
                    samplers=[dict(magFilter=9728, minFilter=9728, wrapS=33071, wrapT=33071)])
    if gl_anims:
        gltf["animations"] = gl_anims
    gltf["extensionsUsed"] = [UNLIT]
    if flip or shifted:
        gltf["extensionsUsed"].append(TEXTURE_TRANSFORM)
    if any(a.get("extras", {}).get("texture_animation") for a in gl_anims):
        gltf["extensionsUsed"].append(ANIMATION_POINTER)
    if model.extras:
        gltf["asset"]["extras"] = model.extras
    while len(buf.data) % 4:
        buf.data.append(0)
    gltf["buffers"] = [dict(byteLength=len(buf.data), uri=f"{name}.bin")]
    with open(os.path.join(folder, f"{name}.bin"), "wb") as f:
        f.write(buf.data)
    with open(os.path.join(folder, f"{name}.gltf"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(gltf, f, separators=(",", ":"))


def _flipbooks(folder, model):
    """Write a PNG per animated picture: the picture with every frame its flipbook
    animations show stacked under it. {material: dict(uri, rows, row_of: {id(track):
    [stack row of the track's frame 0, 1...]})}."""
    stacks, mats = {}, {}
    used = set(model.used_materials())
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
            mats[m] = src
    out = {}
    for src, fb in stacks.items():
        if len(fb["stack"]) == 1:          # nothing changes
            continue
        uri = model.texture_file(src)[:-4] + "_anim.png"
        Image.fromarray(np.concatenate(fb["stack"]), "RGBA").save(os.path.join(folder, uri))
        fb.update(uri=uri, rows=len(fb["stack"]))
        for m, s in mats.items():
            if s == src:
                out[m] = fb
    return out


# --------------------------------------------------------------------------- OBJ

def write_obj(folder, model, source="Final Fantasy VIII (PS1)"):
    name = model.name
    obj = [f"# {name} - ripped from {source} with ff8rip", f"mtllib {name}.mtl"]
    mtl = [f"# {name}"]
    written = set()
    base = 1
    for oname, prims in model.meshes:
        if not any(len(p["tris"]) for p in prims):
            continue
        obj.append(f"o {oname}")
        for prm in prims:
            if not len(prm["tris"]):
                continue
            m = prm["material"]
            mname = model.material_name(m)
            col = prm.get("col")
            for i, p in enumerate(prm["pos"]):
                if col is not None:
                    c = col[i]
                    obj.append(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f} {c[0]:.4f} {c[1]:.4f} {c[2]:.4f}")
                else:
                    obj.append(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}")
            for uv in prm["uv"]:
                obj.append(f"vt {uv[0]:.6f} {1.0 - uv[1]:.6f}")
            for n in prm["nrm"]:
                obj.append(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}")
            obj.append(f"usemtl {mname}")
            for tri in prm["tris"]:
                a, b, c = (int(i) + base for i in tri)
                obj.append(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}")
            base += len(prm["pos"])
            if mname in written:
                continue
            written.add(mname)
            # illum 0: colour only, no lighting (as on the PS1)
            mtl += ["", f"newmtl {mname}", "Ka 1.000 1.000 1.000",
                    "Kd 1.000 1.000 1.000" if m >= 0 else "Kd 0.500 0.500 0.500",
                    "Ks 0.000 0.000 0.000", "d 1.0", "illum 0"]
            if m >= 0:
                mtl.append(f"map_Kd {model.texture_file(m)}")
                if model.materials[m].get("blend", "mask") != "opaque":
                    mtl.append(f"map_d -imfchan m {model.texture_file(m)}")
    with open(os.path.join(folder, f"{name}.obj"), "w", newline="\n") as f:
        f.write("\n".join(obj) + "\n")
    with open(os.path.join(folder, f"{name}.mtl"), "w", newline="\n") as f:
        f.write("\n".join(mtl) + "\n")


# --------------------------------------------------------------------------- COLLADA

def _f(arr, fmt="{:.6g}"):
    return " ".join(fmt.format(float(x)) for x in np.asarray(arr).reshape(-1))


def _mat(m):
    return _f(np.asarray(m).reshape(4, 4))  # COLLADA matrices are row-major


def write_dae(folder, model):
    name = model.name
    X = ['<?xml version="1.0" encoding="utf-8"?>',
         '<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">',
         f'<asset><contributor><authoring_tool>{GENERATOR}</authoring_tool></contributor>'
         '<created>2000-01-01T00:00:00</created><modified>2000-01-01T00:00:00</modified>'
         '<unit name="meter" meter="1"/><up_axis>Y_UP</up_axis></asset>']
    mats_used = model.used_materials()
    X.append("<library_images>")
    for m in mats_used:
        if m >= 0:
            X.append(f'<image id="{name}_img{m:02d}" name="{escape(model.texture_file(m)[:-4])}">'
                     f'<init_from>{escape(model.texture_file(m))}</init_from></image>')
    X.append("</library_images><library_effects>")
    for m in mats_used:
        mid = model.material_name(m)
        X.append(f'<effect id="{name}_{mid}_fx"><profile_COMMON>')
        if m >= 0:
            X.append(f'<newparam sid="surf"><surface type="2D"><init_from>{name}_img{m:02d}</init_from>'
                     f'</surface></newparam><newparam sid="samp"><sampler2D><source>surf</source>'
                     f'<minfilter>NEAREST</minfilter><magfilter>NEAREST</magfilter></sampler2D></newparam>')
            diffuse = '<texture texture="samp" texcoord="UVMap"/>'
        else:
            diffuse = '<color>0.5 0.5 0.5 1</color>'
        # Blender's importer turns COLLADA's unlit <constant> into a black material, so lambert
        double = m >= 0 and model.materials[m].get("double_sided")
        X.append(f'<technique sid="common"><lambert><diffuse>{diffuse}</diffuse></lambert></technique>'
                 + ('<extra><technique profile="MAX3D"><double_sided>1</double_sided></technique>'
                    '<technique profile="GOOGLEEARTH"><double_sided>1</double_sided></technique></extra>'
                    if double else "") + '</profile_COMMON></effect>')
    X.append("</library_effects><library_materials>")
    for m in mats_used:
        mid = model.material_name(m)
        X.append(f'<material id="{name}_{mid}" name="{mid}"><instance_effect url="#{name}_{mid}_fx"/></material>')
    X.append("</library_materials><library_geometries>")

    geoms = []
    for oi, (oname, prims) in enumerate(model.meshes):
        prims = [p for p in prims if len(p["tris"])]
        if not prims:
            continue
        gid = f"{name}_geom{oi:03d}"
        geoms.append((gid, oname, prims))
        pos = np.vstack([p["pos"] for p in prims])
        nrm = np.vstack([p["nrm"] for p in prims])
        uv = np.vstack([p["uv"] for p in prims]).astype(float)
        uv[:, 1] = 1.0 - uv[:, 1]
        has_col = all(p.get("col") is not None for p in prims)
        has_half = all(p.get("col_half") is not None for p in prims)
        X.append(f'<geometry id="{gid}" name="{escape(oname)}"><mesh>')
        srcs = [("pos", pos, "XYZ"), ("nrm", nrm, "XYZ"), ("uv", uv, "ST")]
        if has_col:
            srcs.append(("col", np.vstack([p["col"] for p in prims]), "RGBA"))
        if has_half:
            srcs.append(("colhalf", np.vstack([p["col_half"] for p in prims]), "RGBA"))
        for sid, arr, params in srcs:
            k = len(params)
            X.append(f'<source id="{gid}_{sid}"><float_array id="{gid}_{sid}_a" count="{arr.size}">{_f(arr)}'
                     f'</float_array><technique_common><accessor source="#{gid}_{sid}_a" count="{len(arr)}" '
                     f'stride="{k}">' + "".join(f'<param name="{c}" type="float"/>' for c in params)
                     + "</accessor></technique_common></source>")
        X.append(f'<vertices id="{gid}_v"><input semantic="POSITION" source="#{gid}_pos"/></vertices>')
        base = 0
        for p in prims:
            mid = model.material_name(p["material"])
            X.append(f'<triangles material="{mid}" count="{len(p["tris"])}">'
                     f'<input semantic="VERTEX" source="#{gid}_v" offset="0"/>'
                     f'<input semantic="NORMAL" source="#{gid}_nrm" offset="0"/>'
                     f'<input semantic="TEXCOORD" source="#{gid}_uv" offset="0" set="0"/>'
                     + (f'<input semantic="COLOR" source="#{gid}_col" offset="0" set="0"/>' if has_col else "")
                     + (f'<input semantic="COLOR" source="#{gid}_colhalf" offset="0" set="1"/>' if has_half else "")
                     + f'<p>{" ".join(str(int(i) + base) for i in np.asarray(p["tris"]).reshape(-1))}</p>'
                     f'</triangles>')
            base += len(p["pos"])
        X.append("</mesh></geometry>")
    X.append("</library_geometries>")

    bind_mat_xml = ("<bind_material><technique_common>" + "".join(
        f'<instance_material symbol="{model.material_name(m)}" target="#{name}_{model.material_name(m)}">'
        f'<bind_vertex_input semantic="UVMap" input_semantic="TEXCOORD" input_set="0"/></instance_material>'
        for m in mats_used) + "</technique_common></bind_material>")

    if model.skinned:
        nb = len(model.parents)
        bnames = model.bone_names or [f"bone_{b:02d}" for b in range(nb)]
        jid = [f"{name}_{bn}" for bn in bnames]
        ibm = [np.linalg.inv(m) for m in model.bind_world()]
        X.append("<library_controllers>")
        for gid, _oname, prims in geoms:
            cid = f"{gid}_skin"
            joints = np.concatenate([p["joint"] for p in prims])
            nv = len(joints)
            X.append(f'<controller id="{cid}"><skin source="#{gid}">'
                     f'<bind_shape_matrix>{_mat(np.eye(4))}</bind_shape_matrix>'
                     f'<source id="{cid}_j"><Name_array id="{cid}_j_a" count="{nb}">{" ".join(bnames)}</Name_array>'
                     f'<technique_common><accessor source="#{cid}_j_a" count="{nb}" stride="1">'
                     f'<param name="JOINT" type="name"/></accessor></technique_common></source>'
                     f'<source id="{cid}_ibm"><float_array id="{cid}_ibm_a" count="{16 * nb}">'
                     + " ".join(_mat(m) for m in ibm) +
                     f'</float_array><technique_common><accessor source="#{cid}_ibm_a" count="{nb}" stride="16">'
                     f'<param name="TRANSFORM" type="float4x4"/></accessor></technique_common></source>'
                     f'<source id="{cid}_w"><float_array id="{cid}_w_a" count="1">1</float_array>'
                     f'<technique_common><accessor source="#{cid}_w_a" count="1" stride="1">'
                     f'<param name="WEIGHT" type="float"/></accessor></technique_common></source>'
                     f'<joints><input semantic="JOINT" source="#{cid}_j"/>'
                     f'<input semantic="INV_BIND_MATRIX" source="#{cid}_ibm"/></joints>'
                     f'<vertex_weights count="{nv}"><input semantic="JOINT" source="#{cid}_j" offset="0"/>'
                     f'<input semantic="WEIGHT" source="#{cid}_w" offset="1"/>'
                     f'<vcount>{" ".join("1" for _ in range(nv))}</vcount>'
                     f'<v>{" ".join(f"{int(j)} 0" for j in joints)}</v></vertex_weights>'
                     f'</skin></controller>')
        X.append("</library_controllers>")

        if model.anims:
            frames = []    # per global key: list of local 4x4 per bone
            times, clips = [], []
            start = 0.0
            for a in model.anims:
                F = len(a["t"])
                for k in range(F + 1):
                    kk = min(k, F - 1)
                    times.append(start + k / a["fps"])
                    frames.append([trs(a["t"][kk, b], a["q"][kk, b]) for b in range(nb)])
                clips.append((a["name"], start, start + F / a["fps"]))
                start += (F + 1) / a["fps"]     # one-tick gap between clips
            times = np.array(times)
            X.append("<library_animations>")
            animated = []
            for b in range(nb):
                aid = f"{jid[b]}_anim"
                mats = np.array([fr[b] for fr in frames])
                if b != 0 and np.allclose(mats, mats[0], atol=1e-7) and \
                        np.allclose(mats[0], trs(model.bind_t[b], model.bind_q[b]), atol=1e-7):
                    continue
                animated.append(b)
                n = len(times)
                X.append(f'<animation id="{aid}">'
                         f'<source id="{aid}_in"><float_array id="{aid}_in_a" count="{n}">{_f(times)}</float_array>'
                         f'<technique_common><accessor source="#{aid}_in_a" count="{n}" stride="1">'
                         f'<param name="TIME" type="float"/></accessor></technique_common></source>'
                         f'<source id="{aid}_out"><float_array id="{aid}_out_a" count="{16 * n}">'
                         + " ".join(_mat(m) for m in mats) +
                         f'</float_array><technique_common><accessor source="#{aid}_out_a" count="{n}" stride="16">'
                         f'<param name="TRANSFORM" type="float4x4"/></accessor></technique_common></source>'
                         f'<source id="{aid}_interp"><Name_array id="{aid}_interp_a" count="{n}">'
                         + " ".join("LINEAR" for _ in range(n)) +
                         f'</Name_array><technique_common><accessor source="#{aid}_interp_a" count="{n}" stride="1">'
                         f'<param name="INTERPOLATION" type="name"/></accessor></technique_common></source>'
                         f'<sampler id="{aid}_s"><input semantic="INPUT" source="#{aid}_in"/>'
                         f'<input semantic="OUTPUT" source="#{aid}_out"/>'
                         f'<input semantic="INTERPOLATION" source="#{aid}_interp"/></sampler>'
                         f'<channel source="#{aid}_s" target="{jid[b]}/transform"/></animation>')
            X.append("</library_animations><library_animation_clips>")
            for i, (cname, s, e) in enumerate(clips):
                X.append(f'<animation_clip id="{name}_clip{i:03d}" name="{escape(cname)}" start="{s:.6g}" '
                         f'end="{e:.6g}">' + "".join(f'<instance_animation url="#{jid[b]}_anim"/>' for b in animated)
                         + "</animation_clip>")
            X.append("</library_animation_clips>")

    X.append(f'<library_visual_scenes><visual_scene id="{name}_scene" name="{escape(name)}">')
    if model.skinned:
        children = {b: [] for b in range(nb)}
        roots = []
        for b, p in enumerate(model.parents):
            (roots if p < 0 else children[p]).append(b)

        def emit(b):
            X.append(f'<node id="{jid[b]}" name="{bnames[b]}" sid="{bnames[b]}" type="JOINT">'
                     f'<matrix sid="transform">{_mat(trs(model.bind_t[b], model.bind_q[b]))}</matrix>')
            for c in children[b]:
                emit(c)
            X.append("</node>")

        X.append(f'<node id="{name}_armature" name="{escape(name)}" type="NODE">')
        for r in roots:
            emit(r)
        X.append("</node>")
        for gid, oname, _prims in geoms:
            X.append(f'<node id="{gid}_node" name="{escape(oname)}" type="NODE">'
                     f'<instance_controller url="#{gid}_skin">'
                     + "".join(f"<skeleton>#{jid[r]}</skeleton>" for r in roots)
                     + bind_mat_xml + "</instance_controller></node>")
    else:
        X.append(f'<node id="{name}_root" name="{escape(name)}" type="NODE">')
        for gid, oname, _prims in geoms:
            X.append(f'<node id="{gid}_node" name="{escape(oname)}" type="NODE">'
                     f'<instance_geometry url="#{gid}">' + bind_mat_xml + "</instance_geometry></node>")
        X.append("</node>")
    X.append(f'</visual_scene></library_visual_scenes><scene><instance_visual_scene url="#{name}_scene"/></scene>')
    X.append("</COLLADA>")
    with open(os.path.join(folder, f"{name}.dae"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(X) + "\n")


def write_all(folder, model, formats=("gltf", "dae", "obj")):
    os.makedirs(folder, exist_ok=True)
    for fn in os.listdir(folder):       # PNGs left by an earlier run would linger
        if fn.startswith(f"{model.name}_tex") and fn.endswith(".png"):
            os.remove(os.path.join(folder, fn))
    write_textures(folder, model)
    if "gltf" in formats:
        write_gltf(folder, model)
    if "dae" in formats:
        write_dae(folder, model)
    if "obj" in formats:
        write_obj(folder, model)
