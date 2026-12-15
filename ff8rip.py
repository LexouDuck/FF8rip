#!/usr/bin/env python3
"""
ff8rip - batch-rip 3D models from the PlayStation version of Final Fantasy VIII.

Usage:
    python ff8rip.py "Final Fantasy VIII (Disc 1).cue" ... "(Disc 4).cue" -o out/
    python ff8rip.py DISC1.cue -o out/ --only monsters,party
    python ff8rip.py --sample "Final Fantasy VIII (Disc 1).cue"

Each model gets its own folder, <category>/<name>/, containing:
    <name>.gltf + <name>.bin   skinned mesh, one animation per clip
    <name>.dae                 COLLADA: skinned mesh + all clips on one timeline
    <name>.obj / .mtl          static mesh in the bind pose
    <name>_texNN.png           textures (referenced by all of the above, never embedded)
plus manifest.tsv in the output folder.

Categories: monsters, party (battle body + first weapon), weapons, summons (the Guardian
Forces and other summoned creatures that are skinned models), field (field map
characters and objects: the main characters with every animation the maps give them,
and every other model the maps use), stages (battle scenery, named after their location;
the sky is its own object, "sky_NN").

--sample writes ff8sample_discN.zip: a small, representative part of the disc for
developing and debugging ff8rip without the full image.

Inputs: .cue (+ .bin), .bin, .iso, .bin.ecm, an extracted FF8DISCn.IMG, or a sample zip.
"""
import argparse
import collections
import os
import re
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ff8img import open_input  # noqa: E402
import battle  # noqa: E402
import export  # noqa: E402
import names  # noqa: E402
import rip_battle  # noqa: E402
import rip_field  # noqa: E402
import field  # noqa: E402
import stage  # noqa: E402

CATEGORIES = ("monsters", "party", "weapons", "summons", "field", "stages")
FOLDERS = dict(monsters="Monsters", party="Party", weapons="Weapons", summons="Summons", field="Field",
               stages="Stages")


def log(*a, **k):
    print(*a, **k, flush=True)


def safe(s):
    s = re.sub(r"\s+-\s+", "-", s)
    s = re.sub(r"[^\w\-]+", "_", s).strip("_")
    return s or "unnamed"


def write_tsv(path, rows):
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    keys = keys or ["folder"]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(keys) + "\n")
        for r in rows:
            f.write("\t".join(str(r.get(k, "")).replace("\t", " ") for k in keys) + "\n")


class Ripper:
    def __init__(self, args):
        self.args = args
        self.formats = tuple(args.formats.split(","))
        self.rows = []
        self.used = set()
        self.errors = 0

    def folder(self, category, name):
        """A free folder <category>/<name>, adding _2, _3... if the name is taken."""
        base = safe(name)
        cand, n = base, 1
        while (category, cand.lower()) in self.used:
            n += 1
            cand = f"{base}_{n}"
        self.used.add((category, cand.lower()))
        return cand

    def write(self, category, base, model, info):
        rel = f"{FOLDERS[category]}/{base}"
        path = os.path.join(self.args.out, rel)
        model.name = base
        export.write_all(path, model, self.formats)
        tris = sum(len(p["tris"]) for _n, prims in model.meshes for p in prims)
        self.rows.append(dict(category=category, folder=rel, **info, bones=len(model.parents or []),
                              triangles=tris, textures=len(model.used_materials()), animations=len(model.anims)))

    # ---------------------------------------------------------------- battle

    def battle(self, imgs, cats):
        if "monsters" in cats:
            found = collections.OrderedDict()     # digest -> (code, name, bf, discs)
            for img in imgs:
                for code, name, bf, data in rip_battle.monsters(img, log):
                    d = rip_battle.digest(data)
                    if safe(name) == "unnamed":
                        name = code
                    if d in found:
                        found[d][3].append(img.disc)
                    else:
                        found[d] = (code, name, bf, [img.disc])
            by_name = collections.Counter(safe(v[1]).lower() for v in found.values())
            for d, (code, name, bf, discs) in found.items():
                base = safe(name) if by_name[safe(name).lower()] == 1 else f"{safe(name)}_{code}"
                base = self.folder("monsters", base)
                self.run(lambda: self.write("monsters", base, battle.build_model(base, [bf]),
                                            dict(code=code, name=name, discs=_discs(discs))), code)
            log(f"  monsters: {len(found)}")

        if "party" in cats or "weapons" in cats:
            files = collections.OrderedDict()      # code -> (kind, bf, discs)
            for img in imgs:
                for kind, code, bf, data in rip_battle.party(img, log):
                    if code in files:
                        files[code][2].append(img.disc)
                    else:
                        files[code] = (kind, bf, [img.disc])
            first_weapon, first_body = {}, {}
            for code, (kind, bf, _d) in files.items():
                (first_weapon if kind == "weapon" else first_body).setdefault(code[1], code)
            n_body = n_weap = 0
            for code, (kind, bf, discs) in files.items():
                ch = code[1]
                if kind == "body" and "party" in cats:
                    parts = [bf]
                    w = first_weapon.get(ch)
                    if w:
                        parts.append(files[w][1])
                    name = names.body_name(code)
                    base = self.folder("party", name)
                    info = dict(code=code + (f"+{w}" if w else ""), name=name, discs=_discs(discs))
                    self.run(lambda: self.write("party", base, battle.build_model(base, parts), info), code)
                    n_body += 1
                elif kind == "weapon" and "weapons" in cats:
                    if bf.skel:
                        parts = [bf]
                    elif ch in first_body:
                        parts = [battle.skeleton_only(files[first_body[ch]][1]), bf]
                    else:
                        log(f"  {code}: weapon without a skeleton and no body to hold it, skipped")
                        continue
                    name = names.weapon_name(code)
                    base = self.folder("weapons", name)
                    info = dict(code=code, name=name, discs=_discs(discs))
                    self.run(lambda: self.write("weapons", base, battle.build_model(base, parts), info), code)
                    n_weap += 1
            log(f"  party: {n_body} bodies, {n_weap} weapons")

    # ---------------------------------------------------------------- summons

    def summons(self, imgs):
        found = collections.OrderedDict()      # digest -> (file name, bf, discs)
        for img in imgs:
            for _i, fname, _o, bf, raw in rip_battle.summons(img, log):
                d = rip_battle.digest(raw)
                if d in found:
                    found[d][2].append(img.disc)
                else:
                    found[d] = (fname, bf, [img.disc])
        by_name = collections.Counter(names.summon_name(v[0]) for v in found.values())
        for d, (fname, bf, discs) in found.items():
            name = names.summon_name(fname)
            stem = fname.replace(".", "_")
            base = name if name and by_name[name] == 1 else f"{name}_{stem}" if name else stem
            base = self.folder("summons", base)
            self.run(lambda: self.write("summons", base, battle.build_model(base, [bf], labels={}),
                                        dict(code=fname, name=name or "", discs=_discs(discs))), fname)
        log(f"  summons: {len(found)}")

    # ---------------------------------------------------------------- stages

    def stages(self, imgs):
        found = collections.OrderedDict()
        for img in imgs:
            for code, st, data in rip_battle.stages(img, log):
                d = rip_battle.digest(data)
                if d in found:
                    found[d][2].append(img.disc)
                else:
                    found[d] = (code, st, [img.disc])
        for d, (code, st, discs) in found.items():
            place = names.stage_name(code)
            base = self.folder("stages", f"{code} {place}" if place else code)
            self.run(lambda: self.write("stages", base, stage.build_model(base, st),
                                        dict(code=code, name=place, discs=_discs(discs))), code)
        log(f"  stages: {len(found)}")

    # ---------------------------------------------------------------- field

    def field(self, imgs):
        mains, npcs = rip_field.collect(imgs, log)
        allc = list(mains.values()) + list(npcs.values())
        binds = rip_field.bind_frames(allc)
        for key, c in mains.items():
            code = key.split("@")[0]
            name = names.field_main_name(code)
            base = self.folder("field", name)
            info = dict(code=key, name=name, discs=_discs(c.discs), maps=len(c.places))
            self.run(lambda: self.write("field", base, _field_model(base, c, binds), info), key)
        counts = collections.Counter(c.name for c in npcs.values())
        for key, c in npcs.items():
            name = c.name or f"model_{key[:6]}"
            if c.name and counts[c.name] > 1:
                name = f"{c.name}_{key[:6]}"
            base = self.folder("field", name)
            info = dict(code=c.name or "", name=name, discs=_discs(c.discs), maps=len(c.places))
            self.run(lambda: self.write("field", base, _field_model(base, c, binds), info), name)
        log(f"  field: {len(mains)} main characters, {len(npcs)} other models")

    def run(self, fn, what):
        try:
            fn()
        except Exception:
            self.errors += 1
            log(f"  {what}: FAILED")
            traceback.print_exc()


def _field_model(base, c, binds):
    named = c.named_anims()
    return field.build_model(base, c.fm, [a for _n, a in named], bind=binds.get(id(c)),
                             names=[n for n, _a in named])


def _discs(discs):
    return ",".join(str(d) for d in sorted(set(d for d in discs if d)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("discs", nargs="+", help="disc images (one per disc), FF8DISCn.IMG files or sample zips")
    ap.add_argument("-o", "--out", default="ff8rip_out", help="output folder (default: ff8rip_out)")
    ap.add_argument("--only", help="comma-separated categories to rip: " + ", ".join(CATEGORIES))
    ap.add_argument("--formats", default="gltf,dae,obj", help="output formats (default: gltf,dae,obj)")
    ap.add_argument("--sample", action="store_true",
                    help="instead of ripping, write ff8sample_discN.zip with a small part of each disc")
    ap.add_argument("--with", dest="wanted", default="",
                    help="with --sample: comma-separated extras to include: output folder names of field "
                         "models (their maps' archives), 'summons' (magic overlays), 'world' (whole terrain)")
    ap.add_argument("--tmp", help="folder for temporary files (decoded .ecm images need ~700 MB)")
    args = ap.parse_args()
    cats = CATEGORIES
    if args.only:
        cats = tuple(c.strip().lower() for c in args.only.split(",") if c.strip())
        bad = [c for c in cats if c not in CATEGORIES]
        if bad:
            raise SystemExit(f"--only: unknown categories {bad} (use: {', '.join(CATEGORIES)})")

    with tempfile.TemporaryDirectory(dir=args.tmp) as tmp:
        imgs = []
        for path in args.discs:
            log(f"{path}:")
            img, extra = open_input(path, tmp, log)
            if args.sample:
                from sample import make_sample
                wanted = tuple(w.strip() for w in args.wanted.split(",") if w.strip())
                make_sample(img, extra, f"ff8sample_disc{img.disc or 0}.zip", log, wanted)
                img.close()
            else:
                log(f"  {img.label}: disc {img.disc}, {'PAL' if img.pal else 'NTSC'}")
                imgs.append(img)
        if args.sample:
            return
        os.makedirs(args.out, exist_ok=True)
        r = Ripper(args)
        r.battle(imgs, cats)
        if "summons" in cats:
            r.summons(imgs)
        if "stages" in cats:
            r.stages(imgs)
        if "field" in cats:
            r.field(imgs)
        write_tsv(os.path.join(args.out, "manifest.tsv"), r.rows)
        for img in imgs:
            img.close()
        log(f"done: {len(r.rows)} models in {args.out}" + (f", {r.errors} failed" if r.errors else ""))


if __name__ == "__main__":
    main()
