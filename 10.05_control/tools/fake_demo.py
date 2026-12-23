#!/usr/bin/env python3
# fake_demo.py - stand-in for 10.03_app_demo/4_deploy/demo, for developing the
# control panel on a PC without any DEC gear. Mimics the command line, the
# command file processing (comments, .wait, .print, .end) and the device menu
# closely enough that start / console / stop can be exercised.
#
#   QBC_DEMO=$PWD/tools/fake_demo.py ./qbcontrold
#   QBC_FAKE_BUS=QBUS   emulate QBone behaviour (needs --aw)

import os
import sys
import time

BUS = os.environ.get("QBC_FAKE_BUS", "QBUS")
args = sys.argv[1:]
cmdfile = None
aw = 18 if BUS == "UNIBUS" else 0
i = 0
while i < len(args):
    a = args[i].lstrip("-").lower()
    if a in ("cf", "cmdfile"):
        cmdfile = args[i + 1]
        i += 1
    elif a in ("aw", "addresswidth"):
        aw = int(args[i + 1])
        i += 1
    elif a == "leds":
        i += 1
    i += 1

src = open(cmdfile) if cmdfile else None


def readline(prompt):
    global src
    while src:
        line = src.readline()
        if not line:
            src = None
            break
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith(".wait"):
            ms = int(line[5:].split()[0])
            print("<<<\n<<< Input: waiting for %d milli seconds >>>\n<<<" % ms)
            sys.stdout.flush()
            time.sleep(ms / 1000.0)
            continue
        if low.startswith(".print"):
            print("<<< " + line[7:])
            continue
        if low.startswith(".end"):
            src = None
            break
        print(line)
        return line
    sys.stdout.write(prompt)
    sys.stdout.flush()
    s = sys.stdin.readline()
    if not s:
        time.sleep(0.2)     # demo loops on EOF too
        return ""
    return s.strip()


print("*** QUniBone %s technology demonstrator (FAKE, no hardware)" % BUS)
if os.geteuid() != 0:
    print("(fake) would FATAL: demo must be run as root to use prussdrv")

devices = {}


def device_menu(code):
    if BUS == "QBUS" and not aw:
        print("FATAL: Select address width of CPU via global parameter\n(command line -aw 16/18/22)")
        sys.exit(1)
    print("\n*** Test of device parameter interface and states.")
    cur = None
    while True:
        s = readline("\n%s>>>" % code)
        if not s:
            continue
        f = s.split()
        op = f[0].lower()
        if op == "q":
            print("Disabling devices, stopping PRU.")
            return
        elif op == "pwr":
            print("Power cycle: ACLO/DCLO" if BUS == "UNIBUS" else "Power cycle: DCOK/POK")
        elif op == "init":
            print("INIT pulsed.")
        elif op == "h" and len(f) == 2 and BUS == "QBUS":
            print("HALT %s." % ("asserted" if f[1] != "0" else "released"))
        elif op == "m" and len(f) > 1 and f[1] == "i":
            top = {16: "157776", 18: "757776", 22: "17757776"}.get(aw, "757776")
            print("Now emulating QBone memory in range 00000000..%s with DDR memory." % top)
        elif op == "m" and len(f) > 2 and f[1] == "ll":
            ok = os.path.exists(f[2])
            print(("Loaded MACRO-11 listing from file \"%s\" into memory: 63 words from 010000 to 010174."
                   % f[2]) if ok else "Error: file \"%s\" not found" % f[2])
        elif op == "en" and len(f) == 2:
            devices[f[1].lower()] = True
        elif op == "dis" and len(f) == 2:
            devices[f[1].lower()] = False
        elif op == "sd" and len(f) == 2:
            cur = f[1].lower()
            print("Current device is \"%s\"" % cur)
        elif op == "p" and cur:
            if len(f) == 3:
                print("  %-20s %s" % (f[1], f[2]))
                if f[1] in ("image", "img") and not (os.path.exists(f[2]) or os.path.exists(f[2] + ".gz")):
                    print("Error: image file \"%s\" not found" % f[2])
            elif len(f) == 2 and f[1] in ("image", "img"):
                print("  image                 (none)  [unloaded]")
            elif len(f) == 1:
                print("Parameters of device %s: (fake)" % cur)
        elif op == "ld":
            print("Enabled devices:")
            for k, v in sorted(devices.items()):
                if v:
                    print("- %s" % k)
        elif op == "e" and len(f) == 2:
            print("EXAM %s -> 000000" % f[1])
        elif op == "d" and len(f) == 3:
            print("DEPOSIT %s <- %s" % (f[1], f[2]))
        else:
            print("Unknown command \"%s\"!" % s)


def dg(event):
    import json
    print("@DG " + json.dumps(event, separators=(",", ":")))
    sys.stdout.flush()


def diag_menu(code):
    """Fake "dg" diagnostics menu: canned results in the real @DG format."""
    if BUS == "QBUS" and not aw:
        print("FATAL: Select address width of CPU via global parameter\n(command line -aw 16/18/22)")
        sys.exit(1)
    iopage = {16: "160000", 18: "760000", 22: "17760000"}.get(aw, "760000")
    dg({"ev": "ready", "aw": aw, "iopage": iopage, "halt": 0, "arb": "client"})
    while True:
        s = readline("\n%s>>>" % code)
        if not s:
            continue
        f = s.split()
        op = f[0].lower()
        if op == "q":
            return
        if op == "halt" and len(f) == 2:
            dg({"ev": "halt", "halt": int(f[1] != "0")})
        elif op == "arb" and len(f) == 2:
            dg({"ev": "arb", "mode": "client" if f[1].lower() == "client" else "none"})
        elif op == "info":
            dg({"ev": "info", "aw": aw, "iopage": iopage, "halt": 0, "arb": "client"})
        elif op == "speed":
            dg({"ev": "speed", "single_us": 21.4, "block_us": 1.35})
        elif op == "map":
            dg({"ev": "start", "test": "map", "limit": iopage, "block": 512})
            for pct in (0, 50):
                dg({"ev": "progress", "pct": pct})
                time.sleep(0.3)
            dg({"ev": "range", "start": "0", "end": "757776", "kb": 248})
            dg({"ev": "done", "test": "map", "ranges": 1, "kb": 248, "real_kb": 248})
        elif op == "iop":
            dg({"ev": "start", "test": "iop", "base": iopage})
            for a, b, n in (("772300", "772376", "Kernel PDR/PAR (MMU, 172300)"),
                            ("774400", "774410", "RL11 / RLV11 / RLV12 disk controller (174400)"),
                            ("776500", "776506", "2nd serial line: DLV11 / DLV11-J / KDF11-B SLU2 (176500)"),
                            ("777560", "777566", "Console serial line: DL11 / DLV11 / KDF11-B SLU1 (177560)")):
                dg({"ev": "dev", "start": a, "end": b, "name": n})
            dg({"ev": "done", "test": "iop", "blocks": 4})
        elif op == "march" and len(f) >= 3:
            dg({"ev": "start", "test": "march", "start": f[1], "end": f[2], "words": 126976, "bgs": 5})
            for pct in range(0, 101, 20):
                dg({"ev": "progress", "pct": pct, "elem": pct // 25, "bg": "052525",
                    "errors": 2 if pct > 40 else 0, "eta": 100 - pct})
                time.sleep(0.3)
            dg({"ev": "err", "addr": "123456", "exp": "052525", "got": "052425", "diff": "000100",
                "elem": 1, "op": "r0", "bg": "052525"})
            dg({"ev": "err", "addr": "123460", "exp": "125252", "got": "125352", "diff": "000100",
                "elem": 3, "op": "r1", "bg": "052525"})
            counts = [0] * 16
            counts[6] = 2
            dg({"ev": "bits", "counts": counts})
            dg({"ev": "blocks", "list": [{"start": "120000", "end": "137776", "n": 2, "bits": "000100"}]})
            dg({"ev": "done", "test": "march", "result": "fail", "errors": 2, "timeouts": 0, "secs": 312.5})
        elif op in ("dhv", "dlv", "rlv"):
            csr = f[1] if len(f) > 1 else {"dhv": "760440", "dlv": "776500", "rlv": "774400"}[op]
            dg({"ev": "start", "test": op, "csr": csr})
            if op == "dhv":
                dg({"ev": "step", "test": op, "name": "board answers", "ok": 1, "msg": "CSR %s = 000000" % csr})
                dg({"ev": "step", "test": op, "name": "master reset / self-test", "ok": 1, "msg": "finished in 1.62 s"})
                dg({"ev": "step", "test": op, "name": "firmware ROM", "ok": -1, "msg": "processor 0, version 3"})
                dg({"ev": "step", "test": op, "name": "self-test report", "ok": 1, "msg": "8 of 8 words, 0 error code(s)"})
                for n in range(8):
                    ok = n != 5
                    dg({"ev": "step", "test": op, "name": "line %d loopback" % n, "ok": int(ok),
                        "msg": "125 and 252 came back" if ok else "sent 125, received 100525, expected 102525"})
                dg({"ev": "done", "test": op, "result": "fail", "fails": 1})
            else:
                dg({"ev": "step", "test": op, "name": "board answers", "ok": 0,
                    "msg": "nothing answers at %s" % csr})
                dg({"ev": "done", "test": op, "result": "absent", "fails": 1})
        elif op == "loop" and len(f) >= 3:
            # like the M8044 fault: A and B are the same word, so every read of A is wrong
            import select
            ro = len(f) >= 4 and f[3].lower() == "r"
            dg({"ev": "start", "test": "loop", "a": f[1], "b": f[2], "mode": "r" if ro else "rw"})
            n = 0
            t0 = time.time()
            while True:
                r, _, _ = select.select([sys.stdin], [], [], 0.5)
                if r and sys.stdin.readline().strip().lower() in ("q", "s", "stop"):
                    break
                n += 4000
                dg({"ev": "loop", "n": n, "rate": 8000, "erra": 0 if ro else n, "errb": 0, "to": 0,
                    "expa": "177777", "lasta": "000000", "expb": "000000", "lastb": "000000"})
            dg({"ev": "done", "test": "loop", "n": n, "erra": 0 if ro else n, "errb": 0, "to": 0,
                "secs": round(time.time() - t0, 1)})
        elif op == "e" and len(f) >= 2:
            dg({"ev": "exam", "addr": f[1], "val": "000200"})
        elif op == "d" and len(f) == 3:
            dg({"ev": "deposit", "addr": f[1], "val": f[2], "timeout": 0})
        else:
            print("Unknown command \"%s\"!" % s)


while True:
    print("\n\n*** QUniBone %s technology demonstrator build (fake)" % BUS)
    print("d           Emulate devices, with PDP-11 CPU arbitration")
    print("dc          Emulate devices and CPU, PDP-11 must be disabled.")
    print("q           Quit")
    s = readline("\n>>>").lower()
    if s == "q":
        break
    if s in ("d", "dc"):
        device_menu(s.upper())
    if s == "dg":
        diag_menu("DG")
sys.exit(0)
