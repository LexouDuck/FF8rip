#!/usr/bin/env python3
"""
ff8rip - batch-rip 3D models from the PlayStation version of Final Fantasy VIII.

Usage:
    python ff8rip.py "Final Fantasy VIII (Disc 1).cue" ... "(Disc 4).cue" -o out/
    python ff8rip.py DISC1.cue -o out/ --only monsters,party
    python ff8rip.py DISC1.cue --list                    (what would be ripped)
    python ff8rip.py "Final Fantasy VIII (Disc 1).cue" --dump sample

Each model gets its own folder, <category>/<name>/, containing:
    <name>.gltf + <name>.bin   skinned mesh, one animation per clip
    <name>.glb, .dae, .obj/.mtl, .blend   with --formats (COLLADA: all clips on one timeline;
                               OBJ: static mesh in the bind pose; .blend: made by Blender)
    <name>_texNN.png           textures (referenced by all of the above, never embedded)
plus manifest.tsv in the output folder.

Categories: monsters, party (battle body + first weapon), weapons, summons (the Guardian
Forces and other summoned creatures that are skinned models), field (field map
characters and objects: the main characters with every animation the maps give them,
and every other model the maps use), stages (battle scenery, named after their location;
the sky is its own object, "sky_NN").

--dump sample writes _dump/sample/ff8sample_discN.zip: a small, representative part of the
disc for developing and debugging ff8rip without the full image.

Inputs: .cue (+ .bin), .bin, .iso, .bin.ecm, an extracted FF8DISCn.IMG, or a sample zip.
"""
import argparse
import collections
import copy
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ff8img import open_game  # noqa: E402
import battle  # noqa: E402
import battleseq  # noqa: E402
import export  # noqa: E402
import names  # noqa: E402
import rip_battle  # noqa: E402
import rip_field  # noqa: E402
import field  # noqa: E402
import stage  # noqa: E402
import layout  # noqa: E402
import world  # noqa: E402
from ff8img import MissingData  # noqa: E402
from riplib import cli  # noqa: E402
from riplib.blend import BlendJobs  # noqa: E402
from riplib.log import Log  # noqa: E402

CATEGORIES = ("monsters", "party", "weapons", "summons", "field", "stages", "world")
DUMPS = {"files": "the files of each disc image", "sample": "ff8sample_discN.zip, a small, representative "
         "part of each disc for debugging ff8rip, see --with"}
# top-level output folders (some items go elsewhere: bosses, unused ones, field party
# members, field objects and the bosses' field models)
FOLDERS = dict(monsters="ENEMY", party="PARTY_BATTLE", weapons="WEAPON", summons="SUMMON", field="NPC",
               stages="BG_BATTLE", world="WORLD")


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
        self.formats = cli.formats(args)
        self.blends = BlendJobs(args.blender, args.tmp, log)
        self.rows = []
        self.used = set()
        self.files = set()                  # (folder, file name), lowercased
        self.where = {}
        self.log = Log(verbose=args.verbose)

    def folder(self, category, name, top=None, dirname=None, group=False):
        """A free name for a model: its files are <top>/<dirname>/<name>.*, top defaulting
        to the category's folder and dirname to the name, unless layout.py places that
        file name elsewhere. _2, _3... are added to both if the name is taken. Returns the
        file name; write() knows where it goes. group: the folder may already hold other
        models (versions of this one)."""
        top = top or FOLDERS[category]
        base = safe(name)
        d = safe(dirname) if dirname else base
        if dirname and dirname.startswith("_"):
            d = "_" + d                     # kept for names like "_flat_blue"
        placed = layout.LAYOUT.get(category, {})
        n = 1
        while True:
            cand = base if n == 1 else f"{base}_{n}"
            if (category, cand) not in self.where:
                if cand in placed:          # hand-sorted: may share its folder with others
                    rel = placed[cand]
                    if (rel.lower(), cand.lower()) not in self.files:
                        break
                else:
                    rel = f"{top}/{d}" if n == 1 or group else f"{top}/{d}_{n}"
                    if group and (rel.lower(), cand.lower()) not in self.files:
                        break
                    if rel.lower() not in self.used:
                        break
            n += 1
        self.used.add(rel.lower())
        self.files.add((rel.lower(), cand.lower()))
        self.where[(category, cand)] = rel
        return cand

    def write(self, category, base, model, info):
        rel = self.where[(category, base)]
        path = os.path.join(self.args.out, rel)
        model.name = base
        written = export.write_all(path, model, self.formats, self.blends,
                                   adjust=lambda m: cli.adjust(self.args, m))
        self.log.model(f"{rel}/{base}", str(info.get("code") or "-"), written)
        tris = sum(len(p["tris"]) for _n, prims in model.meshes for p in prims)
        self.rows.append(dict(category=category, folder=rel, **info, bones=len(model.parents or []),
                              triangles=tris, textures=len(model.used_materials()), animations=len(model.anims)))

    # ---------------------------------------------------------------- battle

    def battle(self, imgs, cats):
        # ability names (kernel.bin) to name monster animations after
        kernel = next((k for k in (battleseq.Kernel.find(img) for img in imgs) if k), None)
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
                top, prefix = names.monster_folder(name)
                base = self.folder("monsters", base, top, prefix + base)
                labels = battleseq.animation_labels(bf, kernel) or None
                bones = [_bones(code, bf)]
                self.rip("monsters", base, lambda: battle.build_model(base, [bf], labels=labels, part_bones=bones),
                         dict(code=code, name=name, discs=_discs(discs)), code)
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
                    parts, bones = [bf], [_bones(code, bf)]
                    w = first_weapon.get(ch)
                    if w:
                        parts.append(files[w][1])
                        bones.append(_bones(w, files[w][1], "Weapon "))
                    name = names.body_name(code)
                    base = self.folder("party", name)
                    info = dict(code=code + (f"+{w}" if w else ""), name=name, discs=_discs(discs))
                    # the weapon file holds the body's sequences (Edea's body has her own)
                    labels = battleseq.animation_labels(parts[-1], party=True) or None
                    self.rip("party", base, lambda: battle.build_model(base, parts, labels=labels, part_bones=bones),
                             info, code)
                    n_body += 1
                elif kind == "weapon" and "weapons" in cats:
                    if bf.skel:
                        parts, bones = [bf], [_bones(code, bf)]
                    elif ch in first_body:
                        body = files[first_body[ch]][1]
                        parts = [battle.skeleton_only(body), bf]
                        bones = [_bones(first_body[ch], body), None]
                    else:
                        log(f"  {code}: weapon without a skeleton and no body to hold it, skipped")
                        continue
                    name = names.weapon_name(code)
                    base = self.folder("weapons", name, dirname=name.replace("-", " "))
                    info = dict(code=code, name=name, discs=_discs(discs))
                    labels = battleseq.animation_labels(bf, party=True) or None
                    self.rip("weapons", base, lambda: battle.build_model(base, parts, labels=labels, part_bones=bones),
                             info, code)
                    n_weap += 1
            log(f"  party: {n_body} bodies, {n_weap} weapons")

    # ---------------------------------------------------------------- summons

    def summons(self, imgs):
        """One model per distinct creature: copies of the same mesh in several magic
        files (Angelo in each of his abilities' overlays, Odin and Odin for Zantetsuken
        Reverse...) become one model holding all their animations, clips prefixed with
        the file they come from."""
        found = collections.OrderedDict()      # digest -> (file name, n-th in file, bf, discs)
        for img in imgs:
            nth = collections.Counter()
            for _i, fname, _o, bf, raw in rip_battle.summons(img, log):
                k = nth[fname]
                nth[fname] += 1
                d = rip_battle.digest(raw)
                if d in found:
                    found[d][3].append(img.disc)
                else:
                    found[d] = (fname, k, bf, [img.disc])
        groups = collections.OrderedDict()     # mesh digest -> [(file name, k, bf, discs)]
        for fname, k, bf, discs in found.values():
            mesh = rip_battle.digest(bf.secs[0] + bf.secs[1])
            groups.setdefault(mesh, []).append((fname, k, bf, discs))

        def label(fname, k):
            return names.SUMMON_PROPS.get((fname, k)) or names.summon_name(fname)

        by_name = collections.Counter(label(*g[0][:2]) for g in groups.values())
        for members in groups.values():
            fname, k, bf, _discs0 = members[0]
            name = label(fname, k)
            stem = fname.replace(".", "_")
            base = name if name and by_name[name] == 1 else f"{name}_{stem}" if name else stem
            host = names.SUMMON_WITH.get(name)
            if host:
                # the GF's folder (SUMMON/Brothers_Minotaur for the Brothers, like their boss models)
                where = (layout.LAYOUT.get("summons", {}).get(safe(host))
                         or f"{FOLDERS['summons']}/{safe(names.BOSS_PREFIX.get(host, '') + host)}")
                top, _, sub = where.rpartition("/")
                base = self.folder("summons", base, top=top, dirname=sub, group=True)
            else:
                base = self.folder("summons", base)
            discs = [d for m in members for d in m[3]]
            codes = ",".join(f"{m[0]}" + (f"#{m[1]}" if m[1] else "") for m in members)
            if len(members) > 1:
                part = _merged_anims(bf, members)
                clips = [f"{m[0].split('.')[0]}{'_' + str(m[1]) if m[1] else ''}_anim_{i:02d}"
                         for m in members for i in range(len(m[2].anims))]
            else:
                part, clips = bf, None
            if any((m[0], m[1]) in names.SUMMON_PROPS for m in members):
                part = _double_sided(part)
            self.rip("summons", base, lambda: battle.build_model(base, [part], labels={}, clip_list=clips),
                     dict(code=codes, name=name or "", discs=_discs(discs)), codes)
        log(f"  summons: {len(groups)} models ({len(found)} files)")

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
            # files named by their code alone (the place is in manifest.tsv; the folder
            # comes from layout.py)
            base = self.folder("stages", code, "UNUSED" if code in names.UNUSED_STAGES else None)
            self.rip("stages", base, lambda: stage.build_model(base, st, number=int(code[5:8])),
                     dict(code=code, name=place, discs=_discs(discs)), code)
        log(f"  stages: {len(found)}")

    # ---------------------------------------------------------------- world map

    def world(self, imgs):
        """Terrain (main map + story variants) and wmset's objects, from the first disc
        that has the world map; the other discs only count if their files are the same."""
        src = None
        for img in imgs:
            t = img.world_table()
            if len(t) < 5:
                continue
            try:
                files = [_read_world(img, *t[0]), img.read(*t[2]), img.read(*t[4])]
            except MissingData:
                continue
            d = [rip_battle.digest(f) for f in files]
            if src is None:
                src = files, d, [img.disc]
            elif d == src[1]:
                src[2].append(img.disc)
        if src is None:
            log("  world map: not found")
            return
        (wmx, texl, wmset), _d, discs = src
        tex = world.Textures(texl, wmset)
        nseg = len(wmx) // world.SEGMENT_SIZE
        dl = _discs(discs)
        base = self.folder("world", "World map")
        self.rip("world", base, lambda: world.build_model(base, wmx, tex, world.main_segments()),
                 dict(code="wmx.obj", name="World map", discs=dl), "world map")
        for group, segs in world.variant_groups().items():
            if all(i >= nseg for i, _s in segs):
                continue
            base = self.folder("world", f"World map variant - {group}")
            self.rip("world", base, lambda: world.build_model(base, wmx, tex, segs),
                     dict(code="wmx.obj " + ",".join(str(i) for i, _s in segs),
                          name=world.VARIANT_NOTES[group], discs=dl), group)
        objs = world.objects(wmset)
        for k, obj in enumerate(objs):
            name = world.OBJECT_NAMES[k] if k < len(world.OBJECT_NAMES) else f"Object {k}"
            base = self.folder("world", name)
            self.rip("world", base, lambda: world.build_object(base, obj),
                     dict(code=f"wmset.obj 16/{k}", name=name, discs=dl), name)
        log(f"  world map: {min(nseg, world.MAP_W * world.MAP_H)}/{world.MAP_W * world.MAP_H} segments"
            f" (+{max(0, nseg - world.MAP_W * world.MAP_H)} variants), {len(objs)} objects")

    # ---------------------------------------------------------------- field

    def field(self, imgs):
        mains, npcs = rip_field.collect(imgs, log)
        allc = list(mains.values()) + list(npcs.values())
        binds = rip_field.bind_frames(allc)
        for key, c in mains.items():
            code = key.split("@")[0]
            name = names.field_main_name(code)
            top = "PARTY_FIELD" if names.FIELD_MAIN.get(code) in names.PARTY_CHARACTERS else None
            base = self.folder("field", name, top)
            info = dict(code=key, name=name, discs=_discs(c.discs), maps=len(c.places))
            self.rip("field", base, lambda: _field_model(base, c, binds), info, key)
        counts = collections.Counter(c.name for c in npcs.values())
        taken = set()
        for key, c in npcs.items():
            # files are named with the archive code (p020, o147...), with the hash if several
            # models share the code or it has none; the folder with what the model is: a
            # boss's or a hand-given name (names.py), else for NPCs the name heading the
            # dialogue its entities speak, else the file name
            hashid = key[:6]
            shared = bool(c.name) and counts[c.name] > 1
            fname = (f"{c.name}_{hashid}" if shared else c.name) if c.name else f"model_{hashid}"
            top, label = names.field_model_folder(c.name, hashid)
            who = None
            if label is None and top == "NPC":
                who = label = c.speaker()
                if label is None and not c.name:
                    label = f"npc_{hashid}"
            # versions of a hand-named model (same code, different data) share its folder
            group = shared and who is None and label is not None and not label.startswith("npc_")
            if label is not None and not group:
                if shared:
                    label = f"{label} {hashid}"
                elif (top, label.lower()) in taken:
                    label = f"{label} {c.name or hashid}"
                taken.add((top, label.lower()))
            name = fname
            base = self.folder("field", fname, top, label, group=group)
            info = dict(code=c.name or "", name=who or (label or ""), discs=_discs(c.discs), maps=len(c.places))
            self.rip("field", base, lambda: _field_model(base, c, binds), info, name)
        log(f"  field: {len(mains)} main characters, {len(npcs)} other models")

    def rip(self, category, base, build, info, what):
        """Build a model (build()) and write it; with --list, only say what would be written."""
        if self.args.list:
            self.log.listed(f"{self.where[(category, base)]}/{base}", str(info.get("code") or "-"))
            return
        try:
            self.write(category, base, build(), info)
        except Exception as e:
            self.log.fail(what, e)


def _field_model(base, c, binds):
    named = c.named_anims()
    return field.build_model(base, c.fm, [a for _n, a in named], bind=binds.get(id(c)),
                             names=[n for n, _a in named])


def _bones(code, bf, prefix=""):
    """The bone names of battle file code (names from bone_names.json), or None."""
    n = battle.bone_names(code, len(bf.skel.parents)) if bf.skel else None
    return [prefix + b for b in n] if n else None


def _double_sided(bf):
    """A copy of BattleFile bf with every face double-sided. For the summons' props
    (swords...): their faces all carry the cull-back-faces flag, but the meshes are not
    closed (the sword guards are open), so they show holes; the effects draw them their
    own way."""
    out = copy.copy(bf)
    out.geom = copy.copy(bf.geom)
    out.geom.polys = [p[:4] + (True,) for p in bf.geom.polys]
    return out


def _merged_anims(bf, members):
    """A copy of BattleFile bf with the animations of every member, in order."""
    out = copy.copy(bf)
    out.anims = [a for m in members for a in m[2].anims]
    return out


def _read_world(img, lba, size, chunk=16 * world.SEGMENT_SIZE):
    """wmx.obj, or as much of it as a --dump sample zip has (whole segments)."""
    out = bytearray()
    while len(out) < size:
        n = min(chunk, size - len(out))
        try:
            out += img.read(lba + len(out) // 2048, n)
        except MissingData:
            if chunk > world.SEGMENT_SIZE:
                return _read_world_tail(img, lba, size, out)
            break
    return bytes(out)


def _read_world_tail(img, lba, size, out):
    while len(out) + world.SEGMENT_SIZE <= size:
        try:
            out += img.read(lba + len(out) // 2048, world.SEGMENT_SIZE)
        except MissingData:
            break
    return bytes(out)


def _discs(discs):
    return ",".join(str(d) for d in sorted(set(d for d in discs if d)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("discs", nargs="+", help="disc images (one per disc), FF8DISCn.IMG files or sample zips")
    ap.add_argument("-o", "--out", default="ff8rip_out", help="output folder (default: ff8rip_out)")
    ap.add_argument("--only", help="comma-separated categories to rip: " + ", ".join(CATEGORIES))
    cli.add_formats(ap)
    cli.add_list(ap)
    cli.add_verbose(ap)
    cli.add_blender(ap)
    cli.add_dump(ap, DUMPS)
    ap.add_argument("--with", dest="wanted", default="",
                    help="with --dump sample: comma-separated extras to include: output folder names of field "
                         "models (their maps' archives), 'summons' (magic overlays), 'world' (whole terrain)")
    cli.add_tmp(ap, "decoded .ecm images need ~700 MB")
    cli.add_fps(ap, "the game's: 15 for battle models, 30 for field models")
    cli.add_no_bones(ap, "in the bind pose")
    cli.add_no_anims(ap)
    cli.add_no_tex_anims(ap)
    ap.add_argument("--blender-safe", action="store_true",
                    help="no texture animations in the glTFs (KHR_animation_pointer / KHR_texture_transform)")
    args = ap.parse_args()
    export.TEXTURE_ANIMATIONS = not (args.blender_safe or args.no_tex_anims)
    cats = CATEGORIES
    if args.only:
        cats = tuple(c.strip().lower() for c in args.only.split(",") if c.strip())
        bad = [c for c in cats if c not in CATEGORIES]
        if bad:
            raise SystemExit(f"--only: unknown categories {bad} (use: {', '.join(CATEGORIES)})")

    dumps = cli.dump_kinds(args, DUMPS)
    with cli.tempdir(args, "ff8rip_") as tmp:
        imgs = []
        for path in args.discs:
            log(f"{path}:")
            img, extra = open_game(path, tmp, log)
            if dumps:
                if "files" in dumps:
                    if extra.get("disc") is None:
                        log(f"  {path}: not a disc image, no files to write")
                    else:
                        cli.dump_disc_files(extra["disc"], os.path.join(cli.dump_folder(args.out, "files"),
                                                                        f"disc{img.disc or 0}"), log)
                if "sample" in dumps:
                    from sample import make_sample
                    wanted = tuple(w.strip() for w in args.wanted.split(",") if w.strip())
                    make_sample(img, extra, os.path.join(cli.dump_folder(args.out, "sample"),
                                                         f"ff8sample_disc{img.disc or 0}.zip"), log, wanted)
                img.close()
            else:
                log(f"  {img.label}: disc {img.disc}, {'PAL' if img.pal else 'NTSC'}")
                imgs.append(img)
        if dumps:
            return
        if not args.list:
            os.makedirs(args.out, exist_ok=True)
        r = Ripper(args)
        r.battle(imgs, cats)
        if "summons" in cats:
            r.summons(imgs)
        if "stages" in cats:
            r.stages(imgs)
        if "field" in cats:
            r.field(imgs)
        if "world" in cats:
            r.world(imgs)
        if args.list:
            r.log.listed_done()
            for img in imgs:
                img.close()
            return
        write_tsv(os.path.join(args.out, "manifest.tsv"), r.rows)
        r.log.warnings += r.blends.run()
        for img in imgs:
            img.close()
        r.log.done(args.out)


if __name__ == "__main__":
    main()
