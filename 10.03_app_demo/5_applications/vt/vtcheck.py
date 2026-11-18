#!/usr/bin/env python3
"""vtcheck.py FILE.vt - replay a .vt file on a tiny VT100 model (cursor
moves, erase screen, autowrap mode, text) and check each frame: the screen
must hold exactly one whole logo and nothing else. Prints a few frames."""
import re
import sys

from logo import build

W, H = 80, 24
art = build()
ink = sum(1 for ln in art for ch in ln if ch != " ")
data = open(sys.argv[1], "rb").read().decode("ascii")
scr = [[" "] * W for _ in range(H)]
r = c = 0
wrap = True
frames = bad = flashes = 0
shown = {0, 40, 200}
i = 0
tok = re.compile(r"\033\[(\??)([0-9;]*)([A-Za-z])|\033#\d|\0|[\s\S]")
for m in tok.finditer(data):
    t = m.group(0)
    if t == "\0":
        continue
    if m.group(3):
        priv, args, cmd = m.group(1), m.group(2), m.group(3)
        if cmd == "H":
            p = [int(v) for v in args.split(";")] if args else [1, 1]
            r, c = p[0] - 1, p[1] - 1
            if (r, c) == (23, 79):            # end of a frame
                n = sum(1 for row in scr for ch in row if ch != " ")
                rows = [i for i in range(H) if any(ch != " " for ch in scr[i])]
                cols = [j for j in range(W) if any(scr[i][j] != " " for i in range(H))]
                ok = n == ink and rows[-1] - rows[0] + 1 == len(art) and cols[-1] - cols[0] + 1 == max(len(x.rstrip()) for x in art)
                if not ok:
                    bad += 1
                    if bad < 3:
                        print("BAD frame", frames); print("\n".join("".join(x) for x in scr))
                if frames in shown:
                    print("--- frame %d" % frames); print("\n".join("".join(x).rstrip() for x in scr))
                frames += 1
        elif cmd == "J":
            scr = [[" "] * W for _ in range(H)]
        elif cmd in "hl" and priv and args == "7":
            wrap = cmd == "h"
        elif cmd == "h" and priv and args == "5":
            flashes += 1
        continue
    if t.startswith("\033"):
        continue
    if t in "\r\n":
        continue
    scr[r][c] = t
    if c < W - 1:
        c += 1
    elif wrap:
        c, r = 0, min(H - 1, r + 1)
print("frames %d, bad %d, corner flashes %d" % (frames, bad, flashes))
