"""
Field character models: the main characters (main_chr .mch, animated with every distinct
animation any field map gives them) and every other character model found in the field
maps' character archives (deduplicated across maps and discs).
"""
import collections
import hashlib
import struct

import numpy as np

import field
import fieldscript
import names
from ff8img import MissingData

READ_ERRORS = (field.FormatError, struct.error, ValueError, IndexError, MissingData)


def is_mch(head):
    """Field character model: TIM offsets (flags in their top byte), 0xFFFFFFFF, model
    offset."""
    if len(head) < 16:
        return False
    w = struct.unpack_from(f"<{min(len(head), 64) // 4}I", head, 0)
    if 0xFFFFFFFF not in w[:12]:
        return False
    k = w.index(0xFFFFFFFF)
    return k >= 1 and all(0 < x & 0xFFFFFF < 1 << 20 for x in w[:k]) and k + 1 < len(w) and 0 < w[k + 1] < 1 << 21


def main_count(img, table):
    """How many main_chr models start the field table (tiny dummy files included)."""
    n = 0
    while n < len(table):
        lba, size = table[n]
        if size >= 64 and not is_mch(img.read(lba, 64)):
            break
        n += 1
    return n


def anim_key(a):
    pos, rot = a
    return hashlib.sha1(np.asarray(pos, np.int64).tobytes() + np.asarray(rot, np.int64).tobytes()).hexdigest()


def model_key(fm):
    h = hashlib.sha1()
    h.update(np.asarray(fm.verts, np.int64).tobytes())
    h.update(np.asarray(fm.vbones).tobytes())
    h.update(repr(fm.faces).encode())
    h.update(repr(fm.parents).encode() + repr(fm.lengths).encode())
    for t in fm.tims:
        if t is not None:
            h.update(t.words.tobytes())
            if t.clut is not None:
                h.update(t.clut.tobytes())
    return h.hexdigest()


SLOT_NAMES = ("stand", "walk", "run")


class Collected:
    def __init__(self, fm, name, named_slots=False):
        self.fm = fm
        self.named_slots = named_slots
        self.names = collections.Counter()
        if name:
            self.names[name] += 1
        self.anims = collections.OrderedDict()
        self.slots = collections.defaultdict(collections.Counter)   # anim key -> slot counts
        self.places = set()
        self.discs = set()
        self.speakers = collections.Counter()   # names heading its entities' dialogue

    def speaker(self):
        """The name its entities' dialogue is headed with, if one name clearly dominates
        (more than half of the lines) and isn't a party member's."""
        total = sum(self.speakers.values())
        if not total:
            return None
        name, n = self.speakers.most_common(1)[0]
        if 2 * n <= total or name in names.PARTY_CHARACTERS:
            return None
        return name

    def add_anims(self, anims):
        for i, a in enumerate(anims):
            if a is not None and a[1].shape[1] == self.fm.bone_count:
                k = anim_key(a)
                self.anims.setdefault(k, a)
                self.slots[k][i] += 1

    def named_anims(self):
        """[(clip name, animation)]: the .mch rest pose as "_default" (if any), then every
        distinct animation. The field engine's base animations are slots 0, 1, 2 (stand,
        walk, run): the animation most often in each of those slots comes first, named
        so; the others are numbered in the order they were found."""
        out = []
        if getattr(self.fm, "rest", None) is not None:
            out.append(("_default", self.fm.rest))
        taken = set()
        for slot, label in enumerate(SLOT_NAMES if self.named_slots else ()):
            best = max((k for k in self.anims if k not in taken and self.slots[k][slot]),
                       key=lambda k: self.slots[k][slot], default=None)
            if best is not None:
                taken.add(best)
                out.append((f"anim_{slot:02d}_{label}", self.anims[best]))
        n = len(out) - (1 if out and out[0][0] == "_default" else 0)
        for k, a in self.anims.items():
            if k not in taken:
                out.append((f"anim_{n:02d}", a))
                n += 1
        return out

    def bind_frame(self):
        """The first frame of the stand animation, else of the first one, else the rest pose."""
        named = [a for nm, a in self.named_anims() if nm != "_default"]
        if named:
            return (named[0][0][:1], named[0][1][:1])
        if getattr(self.fm, "rest", None) is not None:
            return self.fm.rest
        return None

    def skeleton_key(self):
        return (tuple(self.fm.parents), self.fm.bone_count)

    @property
    def name(self):
        return self.names.most_common(1)[0][0] if self.names else None


def bind_frames(collected):
    """The bind pose of every model: its stand animation's first frame, or its rest pose;
    for models with neither, the bind frame of a model with the same bone hierarchy, else
    of any model (rotations only), so they're exported standing rather than in the
    all-zero pose (lying along the floor)."""
    by_skel, any_frame = {}, None
    for c in collected:
        if c.anims:
            frame = c.bind_frame()
            by_skel.setdefault(c.skeleton_key(), frame)
            if any_frame is None:
                any_frame = frame
    out = {}
    for c in collected:
        own = c.bind_frame()
        if own is not None:
            out[id(c)] = own
            continue
        f = by_skel.get(c.skeleton_key())
        if f is None and any_frame is not None:
            # stand the model up with a borrowed root rotation, limbs straight
            rot = np.zeros((1, c.fm.bone_count, 3))
            rot[0, 0] = any_frame[1][0, 0]
            f = (any_frame[0], rot)
        out[id(c)] = f
    return out


def collect(imgs, log):
    """(main characters, other characters): dicts key -> Collected."""
    mains = collections.OrderedDict()     # "dNNN" or "dNNN@hash" -> Collected
    npcs = collections.OrderedDict()      # model hash -> Collected
    for img in imgs:
        table = img.field_table()
        if not table:
            log(f"  {img.label}: no field file table found")
            continue
        nmain = main_count(img, table)
        by_index = {}
        for i in range(nmain):
            lba, size = table[i]
            if size < 64:
                continue
            try:
                fm = field.load_mch(img.read(lba, size))
            except READ_ERRORS as e:
                log(f"  d{i:03d}.mch: skipped ({e})")
                continue
            code = f"d{i:03d}"
            key = code
            if key in mains and model_key(mains[key].fm) != model_key(fm):
                key = f"{code}@{model_key(fm)[:6]}"
            c = mains.setdefault(key, Collected(fm, code, named_slots=True))
            c.discs.add(img.disc)
            by_index[i] = c
        n_maps = 0
        for k in range(nmain, len(table)):
            lba, size = table[k]
            if size < 64:
                continue
            try:
                data = img.read(lba, size)
                entries = field.read_archive(data)
            except (MissingData, field.FormatError, struct.error):
                continue
            if not entries:
                continue
            n_maps += 1
            # the map's script, just before its archive: who says what with which model
            speakers = {}
            if k > 0:
                try:
                    speakers = fieldscript.model_speakers(img.read(*table[k - 1]))
                except (MissingData, struct.error, ValueError, IndexError):
                    speakers = {}
            for m, e in enumerate(entries):
                try:
                    if e.main_index is not None:
                        c = by_index.get(e.main_index)
                        if c is None:
                            continue
                        c.add_anims(field.read_animations(field.entry_data(data, e), 0, c.fm.bone_count))
                    else:
                        fm = field.load_npc(data, e, entries)
                        key = model_key(fm)
                        c = npcs.setdefault(key, Collected(fm, None))
                        if e.name:
                            c.names[e.name] += 1
                        c.add_anims(fm.anims)
                        c.discs.add(img.disc)
                    c.places.add((img.disc, k))
                    c.speakers.update(speakers.get(m, {}))
                except READ_ERRORS as ex:
                    log(f"  field file {k}, {e.name}: skipped ({ex})")
        log(f"  {img.label}: {len(by_index)} main character models, {n_maps} field maps")
    return mains, npcs
