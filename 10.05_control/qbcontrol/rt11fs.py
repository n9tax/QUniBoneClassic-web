"""Files on RT-11 disk images: list, read, write, delete.

Works on the image file directly, a block at a time (images can be hundreds
of MB, or shorter than the volume when the end was never written). The
caller makes sure no PDP-11 is using the image at the same time.

RT-11 volume layout: home block = block 1; directory = segments of 2 blocks
from block 6. Segment header (5 words): total segments, next segment,
highest segment in use (segment 1 only), extra bytes per entry, start block
of the segment's first file. Entry: status, name (2 words RAD50), type
(1 word RAD50), length in blocks, job/channel, date, then the extra bytes.
"""
import os
import re
import struct

R50 = " ABCDEFGHIJKLMNOPQRSTUVWXYZ$.%0123456789"
S_TENT, S_EMPTY, S_PERM, S_END = 0o400, 0o1000, 0o2000, 0o4000
SEG_BYTES = 1024
HOME_ID_OFFSET = 0o760

# Types that are lines of text: shown in the editor, and converted on the
# way in (line ends to CR LF) and out (block padding removed).
TEXT_TYPES = {"MAC", "COM", "TXT", "BAS", "FOR", "FTN", "CND", "ANS", "MAP", "LST", "DOC",
              "HLP", "INI", "CTL", "CMD", "BAT", "PAS", "C", "H", "ASM", "DAT", "DIR", "TEC",
              "MEM", "RNO", "README", "SRC", "OLD", "BAK", "NEW"}

NAME_RE = re.compile(r"^[A-Z0-9$]{1,6}(\.[A-Z0-9$]{0,3})?$")


class Rt11Error(Exception):
    pass


def r50_word(s):
    s = (s + "   ")[:3]
    return R50.index(s[0]) * 1600 + R50.index(s[1]) * 40 + R50.index(s[2])


def r50_str(w):
    if w >= 40 * 40 * 40:
        return "???"
    return R50[w // 1600] + R50[(w // 40) % 40] + R50[w % 40]


def split_name(name):
    name = (name or "").strip().upper()
    if not NAME_RE.match(name):
        raise Rt11Error("RT-11 names are 1-6 letters/digits, a dot and up to 3 more (like GAME.SAV)")
    base, _, typ = name.partition(".")
    return base, typ


def is_text(name):
    return split_name(name)[1] in TEXT_TYPES


def date_str(w):
    if not w:
        return ""
    month, day = (w >> 10) & 15, (w >> 5) & 31
    year = 1972 + (w & 31) + 32 * ((w >> 14) & 3)
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return "-BAD-"
    return "%04d-%02d-%02d" % (year, month, day)


def to_rt11_text(data):
    """Host text -> RT-11: CR LF line ends, no ^Z, NUL padding added later."""
    data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").rstrip(b"\x00\x1a")
    return data.replace(b"\n", b"\r\n")


def from_rt11_text(data):
    """RT-11 text -> host: drop the NUL padding and a ^Z end mark."""
    end = data.find(b"\x00")
    if end >= 0:
        data = data[:end]
    return data.rstrip(b"\x1a")


class Volume:
    def __init__(self, path, write=False):
        self.path = path
        self.f = open(path, "r+b" if write else "rb")
        self.size = os.fstat(self.f.fileno()).st_size

    def close(self):
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # -- raw blocks (past the end of a short image reads as zeros)
    def read_blocks(self, blk, n):
        self.f.seek(blk * 512)
        d = self.f.read(n * 512)
        return d + bytes(n * 512 - len(d))

    def write_blocks(self, blk, data):
        self.f.seek(blk * 512)
        self.f.write(data)

    # -- directory
    def check(self):
        """Raise Rt11Error unless this looks like an RT-11 volume."""
        if self.size < 8 * 512:
            raise Rt11Error("Too small to be an RT-11 disk")
        hdr = struct.unpack("<5H", self.read_blocks(6, 1)[:10])
        total, nxt, high, extra, start = hdr
        if not (1 <= total <= 31 and nxt <= total and 1 <= high <= total
                and extra % 2 == 0 and extra < 100 and start == 6 + 2 * total):
            home = self.read_blocks(1, 1)[HOME_ID_OFFSET:HOME_ID_OFFSET + 12]
            raise Rt11Error("No RT-11 directory on this image%s"
                            % (" (it says %r)" % home.decode("latin-1").strip() if home.strip(b"\0 ") else ""))
        return hdr

    def segments(self):
        """Yield (segment number, header list, entry list) in chain order."""
        seg, seen = 1, set()
        while seg:
            if seg in seen or seg > 31:
                raise Rt11Error("Directory segment chain is broken")
            seen.add(seg)
            raw = self.read_blocks(6 + (seg - 1) * 2, 2)
            hdr = list(struct.unpack_from("<5H", raw, 0))
            extra = hdr[3]
            ents, p = [], 10
            while p + 2 <= SEG_BYTES:
                st, = struct.unpack_from("<H", raw, p)
                if st & S_END:
                    break
                if p + 14 + extra > SEG_BYTES:
                    raise Rt11Error("Directory segment %d runs off its end" % seg)
                e = list(struct.unpack_from("<6H", raw, p + 2))
                ents.append([st] + e + [raw[p + 14:p + 14 + extra]])
                p += 14 + extra
            yield seg, hdr, ents
            seg = hdr[1]

    def write_segment(self, seg, hdr, ents):
        extra = hdr[3]
        if 10 + len(ents) * (14 + extra) + 2 > SEG_BYTES:
            raise Rt11Error("Directory segment %d is full" % seg)
        buf = bytearray(SEG_BYTES)
        struct.pack_into("<5H", buf, 0, *hdr)
        p = 10
        for e in ents:
            struct.pack_into("<7H", buf, p, *e[:7])
            buf[p + 14:p + 14 + extra] = e[7]
            p += 14 + extra
        struct.pack_into("<H", buf, p, S_END)
        self.write_blocks(6 + (seg - 1) * 2, bytes(buf))

    def listing(self):
        self.check()
        files, free, used = [], 0, 0
        for seg, hdr, ents in self.segments():
            blk = hdr[4]
            for e in ents:
                st, n1, n2, typ, ln, jc, dt = e[:7]
                if st & S_PERM:
                    name = (r50_str(n1) + r50_str(n2)).strip()
                    t = r50_str(typ).strip()
                    full = name + ("." + t if t else ".")
                    files.append({"name": full, "blocks": ln, "start": blk, "date": date_str(dt),
                                  "text": t in TEXT_TYPES, "protected": bool(st & 0o100000)})
                    used += ln
                elif st & S_EMPTY:
                    free += ln
                blk += ln
        return {"files": files, "free": free, "used": used}

    def _find(self, name):
        base, typ = split_name(name)
        want = (r50_word(base[:3]), r50_word(base[3:6]), r50_word(typ))
        for seg, hdr, ents in self.segments():
            blk = hdr[4]
            for i, e in enumerate(ents):
                if e[0] & S_PERM and tuple(e[1:4]) == want:
                    return seg, hdr, ents, i, blk
                blk += e[4]
        return None

    def read_file(self, name):
        self.check()
        hit = self._find(name)
        if not hit:
            raise Rt11Error("No file %s" % name.upper())
        seg, hdr, ents, i, blk = hit
        return self.read_blocks(blk, ents[i][4])

    def delete_file(self, name):
        self.check()
        hit = self._find(name)
        if not hit:
            raise Rt11Error("No file %s" % name.upper())
        seg, hdr, ents, i, blk = hit
        if ents[i][0] & 0o100000:
            raise Rt11Error("%s is protected" % name.upper())
        ents[i][0] = S_EMPTY
        self._merge_empties(ents)
        self.write_segment(seg, hdr, ents)

    @staticmethod
    def _merge_empties(ents):
        i = 0
        while i + 1 < len(ents):
            a, b = ents[i], ents[i + 1]
            if a[0] & S_EMPTY and b[0] & S_EMPTY:
                a[4] += b[4]
                del ents[i + 1]
            else:
                i += 1

    def write_file(self, name, data):
        """Store data under name, replacing a file of that name. The new copy
        is written as a tentative entry first (as RT-11 does while a file is
        open), so a full disk never costs the old copy."""
        self.check()
        base, typ = split_name(name)
        words = (r50_word(base[:3]), r50_word(base[3:6]), r50_word(typ))
        nblk = max(1, (len(data) + 511) // 512)
        data = data + bytes(nblk * 512 - len(data))
        placed = None
        for seg, hdr, ents in self.segments():
            extra = hdr[3]
            room = (SEG_BYTES - 10 - 2) // (14 + extra) - len(ents)
            blk = hdr[4]
            for i, e in enumerate(ents):
                if e[0] & S_EMPTY and e[4] >= nblk and (e[4] == nblk or room >= 2):
                    rest = e[4] - nblk
                    new = [S_TENT, words[0], words[1], words[2],
                           nblk, 0, 0, bytes(extra)]   # no date: V5.5 shows dates past 1999 as -BAD-
                    ents[i:i + 1] = [new] + ([[S_EMPTY, 0, 0, 0, rest, 0, 0, bytes(extra)]] if rest else [])
                    self.write_blocks(blk, data)
                    self.write_segment(seg, hdr, ents)
                    placed = blk
                    break
                blk += e[4]
            if placed is not None:
                break
        if placed is None:
            raise Rt11Error("No room for %d blocks: the disk is full or needs SQUEEZE in RT-11" % nblk)
        if self._find(name):
            self.delete_file(name)
        for seg, hdr, ents in self.segments():
            blk = hdr[4]
            for e in ents:
                if e[0] & S_TENT and tuple(e[1:4]) == words and blk == placed:
                    e[0] = S_PERM
                    self.write_segment(seg, hdr, ents)
                    return {"name": name.upper(), "blocks": nblk, "start": placed}
                blk += e[4]
        raise Rt11Error("Lost track of the new copy of %s" % name.upper())
