"""
PlayStation basics shared by every FF8 format: LZS decompression, TIM images, 15-bit
colours, and a virtual VRAM (1024x512 16-bit words) that textures are cut out of the way
the GPU reads them (texture page + palette).
"""
import struct

import numpy as np


# --------------------------------------------------------------------------- LZS

def lzs_decompress(data, offset=0, size=None):
    """FF8's LZSS ("LZS"/ALZ1): u32 compressed size, then flag bytes read LSB-first
    (1 = literal, 0 = 2-byte back-reference into a 4 KiB ring buffer that starts zeroed with
    the write position at 0xFEE; offset = b0 | (b1 & 0xF0) << 4, length = (b1 & 0xF) + 3)."""
    if size is None:
        size = struct.unpack_from("<I", data, offset)[0]
    src = memoryview(data)[offset + 4:offset + 4 + size]
    n = len(src)
    ring = bytearray(4096)
    rpos = 0xFEE
    out = bytearray()
    i = 0
    while i < n:
        flags = src[i]
        i += 1
        for bit in range(8):
            if i >= n:
                break
            if flags & 1:
                b = src[i]
                i += 1
                out.append(b)
                ring[rpos] = b
                rpos = (rpos + 1) & 0xFFF
            else:
                if i + 1 >= n:
                    i = n
                    break
                lo, hi = src[i], src[i + 1]
                i += 2
                ref = lo | ((hi & 0xF0) << 4)
                for _k in range((hi & 0x0F) + 3):
                    b = ring[ref]
                    ref = (ref + 1) & 0xFFF
                    out.append(b)
                    ring[rpos] = b
                    rpos = (rpos + 1) & 0xFFF
            flags >>= 1
    return bytes(out)


def looks_like_lzs(data, file_size):
    """True if data starts with an LZS size word that fits the file it came from."""
    if len(data) < 8:
        return False
    s = struct.unpack_from("<I", data, 0)[0]
    return 0 < s and file_size - 4 <= s + 7 and s <= file_size + 2048


# --------------------------------------------------------------------------- colours / TIM

def psx_color_to_rgba(words):
    """15-bit PSX colours (any shape) -> RGBA uint8 (..., 4). 0x0000 is the GPU's
    transparent colour; everything else is opaque (the STP bit only matters for
    semi-transparent polygons)."""
    w = np.asarray(words, np.uint16)
    r = (w & 31).astype(np.uint16)
    g = ((w >> 5) & 31).astype(np.uint16)
    b = ((w >> 10) & 31).astype(np.uint16)
    out = np.empty(w.shape + (4,), np.uint8)
    out[..., 0] = (r << 3) | (r >> 2)
    out[..., 1] = (g << 3) | (g >> 2)
    out[..., 2] = (b << 3) | (b >> 2)
    out[..., 3] = np.where(w == 0, 0, 255)
    return out


def expand_indices(words, mode):
    """Texture words (H, W) -> palette indices (H, W*4) for 4bpp, (H, W*2) for 8bpp."""
    w = np.asarray(words, np.uint16)
    if mode == 0:
        out = np.empty(w.shape[:-1] + (w.shape[-1] * 4,), np.uint16)
        for k in range(4):
            out[..., k::4] = (w >> (4 * k)) & 15
        return out
    out = np.empty(w.shape[:-1] + (w.shape[-1] * 2,), np.uint16)
    out[..., 0::2] = w & 255
    out[..., 1::2] = w >> 8
    return out


class TIM:
    """A TIM image: bpp mode (0=4, 1=8, 2=15, 3=24 bit), image rectangle in VRAM words and
    its 16-bit words, and the CLUT rectangle + words if any."""

    def __init__(self, data, offset=0):
        magic, flags = struct.unpack_from("<II", data, offset)
        if magic != 0x10 or (flags & ~0xB) != 0:
            raise ValueError("not a TIM")
        self.mode = flags & 3
        p = offset + 8
        self.clut = None
        self.clut_rect = None
        if flags & 8:
            ln, x, y, w, h = struct.unpack_from("<IHHHH", data, p)
            if w * h * 2 + 12 > ln or w == 0 or h == 0:
                raise ValueError("bad TIM CLUT block")
            self.clut_rect = (x, y, w, h)
            self.clut = np.frombuffer(data, np.uint16, w * h, p + 12).reshape(h, w).copy()
            p += ln
        ln, x, y, w, h = struct.unpack_from("<IHHHH", data, p)
        if w == 0 or h == 0 or w * h * 2 + 12 > ln:
            raise ValueError("bad TIM image block")
        self.rect = (x, y, w, h)
        self.words = np.frombuffer(data, np.uint16, w * h, p + 12).reshape(h, w).copy()
        self.end = p + ln

    @property
    def pixel_width(self):
        return self.rect[2] * (4, 2, 1, 1)[self.mode] if self.mode < 3 else self.rect[2] * 2 // 3

    @property
    def height(self):
        return self.rect[3]

    def palette(self, row=0):
        if self.clut is None:
            return None
        return self.clut[min(row, self.clut.shape[0] - 1)]

    def rgba(self, clut_row=0, palette=None):
        """The whole image as RGBA through palette row clut_row (or an explicit palette)."""
        if self.mode == 2:
            return psx_color_to_rgba(self.words)
        if self.mode == 3:
            raw = self.words.view(np.uint8).reshape(self.rect[3], -1)[:, :self.pixel_width * 3]
            rgb = raw.reshape(self.rect[3], -1, 3)
            return np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])
        pal = palette if palette is not None else self.palette(clut_row)
        n = 16 if self.mode == 0 else 256
        p = np.zeros(n, np.uint16)
        if pal is not None:
            p[:min(n, len(pal))] = pal[:n]
        return psx_color_to_rgba(p)[expand_indices(self.words, self.mode)]


def find_tims(data, start=0, end=None, step=4):
    """All TIMs that parse at step-aligned offsets in data[start:end]: list of (offset, TIM)."""
    end = len(data) if end is None else end
    out = []
    p = start
    while p + 20 <= end:
        if data[p] == 0x10 and data[p + 1:p + 4] == b"\0\0\0" and data[p + 5:p + 8] == b"\0\0\0":
            try:
                t = TIM(data, p)
                if t.end <= end:
                    out.append((p, t))
                    p = t.end
                    continue
            except (ValueError, struct.error):
                pass
        p += step
    return out


# --------------------------------------------------------------------------- VRAM

VRAM_W, VRAM_H = 1024, 512


def tpage_info(tpage):
    """tpage word -> (x in words, y in lines, depth 0=4bpp 1=8bpp 2=15bpp, blend mode)."""
    return (tpage & 15) * 64, ((tpage >> 4) & 1) * 256, (tpage >> 7) & 3, (tpage >> 5) & 3


def clut_info(clut):
    """CLUT word -> (x in words, y in lines)."""
    return (clut & 63) * 16, (clut >> 6) & 0x1FF


class VRAM:
    def __init__(self):
        self.words = np.zeros((VRAM_H, VRAM_W), np.uint16)
        self.filled = np.zeros((VRAM_H, VRAM_W), bool)

    def paste(self, x, y, data):
        h, w = data.shape
        w2, h2 = min(w, VRAM_W - x), min(h, VRAM_H - y)
        if w2 <= 0 or h2 <= 0:
            return
        self.words[y:y + h2, x:x + w2] = data[:h2, :w2]
        self.filled[y:y + h2, x:x + w2] = True

    def load_tim(self, tim, at=None, clut_at=None):
        """Paste a TIM at its own VRAM position, or at (x, y) / (cx, cy) if given."""
        if tim.clut is not None:
            cx, cy = clut_at if clut_at else tim.clut_rect[:2]
            self.paste(cx, cy, tim.clut)
        x, y = at if at else tim.rect[:2]
        self.paste(x, y, tim.words)

    def page(self, tpage, clut):
        """RGBA image (256 lines, 256 px wide) of a texture page read through a CLUT."""
        px, py, mode, _abr = tpage_info(tpage)
        if mode == 3:
            mode = 2
        wwords = {0: 64, 1: 128, 2: 256}[mode]
        words = np.zeros((256, wwords), np.uint16)
        sub = self.words[py:py + 256, px:px + wwords]
        words[:sub.shape[0], :sub.shape[1]] = sub
        if mode == 2:
            return psx_color_to_rgba(words)
        cx, cy = clut_info(clut)
        n = 16 if mode == 0 else 256
        pal = np.zeros(n, np.uint16)
        row = self.words[cy, cx:cx + n]
        pal[:len(row)] = row
        return psx_color_to_rgba(pal)[expand_indices(words, mode)]
