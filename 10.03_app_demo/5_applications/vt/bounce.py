#!/usr/bin/env python3
"""bounce.py [--baud B] [--fps F] [--seconds S] OUT.vt

The N9TAX LABS logo bouncing around a VT100 screen like an old DVD player's
screen saver. Each bounce changes the character the logo is drawn with (the
VT100 has no colours); hitting a corner flashes the whole screen.

Each frame sends only the changed parts of the screen (cursor moves + text).
Timing comes from the line speed, as with the classic .vt files: at 9600
baud a frame takes about 0.4 s. With --fps a frame is padded with ESC[0m (which
changes nothing on screen) so it plays at that rate at --baud; without it frames
just follow each other as fast as the line goes.
Play: cat OUT.vt on a 9600 baud console, or "pv -qL 960 OUT.vt" on a PC."""
import argparse

from logo import build

ESC = "\033"
W, H = 80, 24
FILLS = "#@%&$8"
PAD = ESC + "[0m"     # harmless filler for pauses: RT-11's TYPE drops NULs


def pad(nchars):
    return PAD * max(0, int(nchars) // len(PAD))


def paint(fill, x, y, art):
    scr = [[" "] * W for _ in range(H)]
    for r, line in enumerate(art):
        for c, ch in enumerate(line):
            if ch != " ":
                scr[y + r][x + c] = fill if ch == "#" else ch
    return scr


def diff(old, new, merge=5):
    """Escape sequences that turn screen old into new."""
    out = []
    for r in range(H):
        cols = [c for c in range(W) if old[r][c] != new[r][c]]
        if not cols:
            continue
        spans, s, e = [], cols[0], cols[0]
        for c in cols[1:]:
            if c - e <= merge:
                e = c
            else:
                spans.append((s, e)); s = e = c
        spans.append((s, e))
        for s, e in spans:
            out.append("%s[%d;%dH%s" % (ESC, r + 1, s + 1, "".join(new[r][s:e + 1])))
    return "".join(out)


def plan(art, frames, x, y, dx, dy):
    """Positions and events for each frame."""
    w, h = len(art[0]), len(art)
    xmax, ymax = W - w, H - h
    seq = []
    for _ in range(frames):
        ev = []
        nx, ny = x + dx, y + dy
        if nx < 0 or nx > xmax:
            dx = -dx; nx = x + dx; ev.append("x")
        if ny < 0 or ny > ymax:
            dy = -dy; ny = y + dy; ev.append("y")
        x, y = nx, ny
        # a corner: both edges reached on this step
        corner = (x in (0, xmax)) and (y in (0, ymax))
        seq.append((x, y, ev, corner))
    return seq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--fps", type=float, default=0)
    ap.add_argument("--seconds", type=float, default=150)
    a = ap.parse_args()
    art = build()
    w, h = len(art[0]), len(art)
    cps = a.baud / 10.0

    # start where the path reaches a corner about a third of the way in
    best = None
    est = int(a.seconds * (a.fps or 2.4))
    for sx in range(0, W - w + 1, 2):
        for sy in range(0, H - h + 1):
            seq = plan(art, est, sx, sy, 2, 1)
            hits = [i for i, f in enumerate(seq) if f[3]]
            if hits:
                score = abs(hits[0] - est // 3)
                if best is None or score < best[0]:
                    best = (score, sx, sy)
    _, sx, sy = best if best else (0, 3, 2)

    out = [ESC + "[0m", ESC + "[?7l", ESC + "[?5l", ESC + "[2J", ESC + "[H"]
    blank = [[" "] * W for _ in range(H)]
    fill = 0
    cur = blank
    x, y = sx, sy
    new = paint(FILLS[fill], x, y, art)
    out.append(diff(cur, new)); cur = new
    total = 0
    nframes = 0
    for x, y, ev, corner in plan(art, 100000, sx, sy, 2, 1):
        if ev:
            fill = (fill + 1) % len(FILLS)
        new = paint(FILLS[fill], x, y, art)
        f = diff(cur, new) + ESC + "[24;80H"
        cur = new
        if corner:
            for _ in range(3):
                f += ESC + "[?5h" + pad(cps * 0.15) + ESC + "[?5l" + pad(cps * 0.15)
        if a.fps:
            f += pad(cps / a.fps - len(f))
        out.append(f)
        total += len(f)
        nframes += 1
        if total / cps >= a.seconds and not corner:
            break
    # finish: logo in the middle, normal modes back
    cx, cy = (W - w) // 2, (H - h) // 2
    out.append(ESC + "[2J" + diff(blank, paint("#", cx, cy, art)))
    out.append(ESC + "[?7h" + ESC + "[24;1H")
    data = "".join(out).encode("ascii")
    open(a.out, "wb").write(data)
    print("%s: %d frames, %d bytes, %.0f s at %d baud (start %d,%d)"
          % (a.out, nframes, len(data), len(data) / cps, a.baud, sx, sy))


if __name__ == "__main__":
    main()
