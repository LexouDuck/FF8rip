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


class Collected:
    def __init__(self, fm, name):
        self.fm = fm
        self.names = collections.Counter()
        if name:
            self.names[name] += 1
        self.anims = collections.OrderedDict()
        self.first = collections.Counter()     # anim key -> times it was a map's first
        self.places = set()
        self.discs = set()

    def add_anims(self, anims):
        for i, a in enumerate(anims):
            if a is not None and a[1].shape[1] == self.fm.bone_count:
                k = anim_key(a)
                self.anims.setdefault(k, a)
                if i == 0:
                    self.first[k] += 1

    def ordered_anims(self):
        """All distinct animations, the one maps most often list first (the idle stance,
        used as the bind pose) at the front."""
        anims = list(self.anims.items())
        if self.first:
            best = self.first.most_common(1)[0][0]
            anims.sort(key=lambda kv: kv[0] != best)
        return [a for _k, a in anims]

    def skeleton_key(self):
        return (tuple(self.fm.parents), self.fm.bone_count)

    @property
    def name(self):
        return self.names.most_common(1)[0][0] if self.names else None


def bind_frames(collected):
    """For models seen without any animation: the first frame of the bind animation of a
    model with the same bone hierarchy, else of any model (rotations only), so they're
    exported standing rather than in the all-zero pose (lying along the floor)."""
    by_skel, any_frame = {}, None
    for c in collected:
        anims = c.ordered_anims()
        if anims:
            frame = (anims[0][0][:1], anims[0][1][:1])
            by_skel.setdefault(c.skeleton_key(), frame)
            if any_frame is None:
                any_frame = frame
    out = {}
    for c in collected:
        if c.anims:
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
            c = mains.setdefault(key, Collected(fm, code))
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
            for e in entries:
                try:
                    if e.main_index is not None:
                        c = by_index.get(e.main_index)
                        if c is None:
                            continue
                        c.add_anims(field.read_animations(field.entry_data(data, e), 0, c.fm.bone_count))
                    else:
                        fm = field.load_npc(data, e)
                        key = model_key(fm)
                        c = npcs.setdefault(key, Collected(fm, None))
                        if e.name:
                            c.names[e.name] += 1
                        c.add_anims(fm.anims)
                        c.discs.add(img.disc)
                    c.places.add((img.disc, k))
                except READ_ERRORS as ex:
                    log(f"  field file {k}, {e.name}: skipped ({ex})")
        log(f"  {img.label}: {len(by_index)} main character models, {n_maps} field maps")
    return mains, npcs
