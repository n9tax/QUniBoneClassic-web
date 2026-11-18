#!/usr/bin/env python3
"""make_manual.py - build 11nix-manual.pdf, the 11nix user's manual.

    python3 make_manual.py [output.pdf]

Needs reportlab (pip install reportlab).  The screen examples in it are
copied from real 11nix sessions (the PDP-11/23+ console, or SIMH).
"""
import sys
from xml.sax.saxutils import escape

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle, CondPageBreak, PageBreak, KeepTogether, NextPageTemplate)
from reportlab.platypus.tableofcontents import TableOfContents

OUT = sys.argv[1] if len(sys.argv) > 1 else "11nix-manual.pdf"

# Plain Flate streams: ReportLab's default ASCII85+Flate pair is valid PDF,
# but the CUPS pdftopdf filter (libcupsfilters 2.x) cannot decode it and
# prints blank pages ("Unsupported compound stream filter").
rl_config.useA85 = 0

INK = colors.HexColor("#1d1d1f")
MUTED = colors.HexColor("#5b5b60")
ACCENT = colors.HexColor("#8a3b12")      # DEC-ish rust
RULE = colors.HexColor("#d9d4cc")
SHADE = colors.HexColor("#f6f3ee")
NOTE_BG = colors.HexColor("#fbf1e6")
WARN_BG = colors.HexColor("#f9e4dc")

body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.4, leading=12.6, textColor=INK,
                      spaceAfter=5)
small = ParagraphStyle("small", parent=body, fontSize=8.2, leading=10.4, textColor=MUTED)
cell = ParagraphStyle("cell", parent=body, fontSize=8.6, leading=11, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
cmd = ParagraphStyle("cmd", parent=cell, fontName="Courier-Bold", fontSize=8.4)
h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=19, leading=23, textColor=INK,
                    spaceBefore=0, spaceAfter=10)
h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11.5, leading=14.5, textColor=ACCENT,
                    spaceBefore=10, spaceAfter=4)
code = ParagraphStyle("code", fontName="Courier", fontSize=7.8, leading=9.8, textColor=INK,
                      alignment=TA_LEFT)
bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=2.5)
toc1 = ParagraphStyle("toc1", fontName="Helvetica-Bold", fontSize=10.5, leading=15, textColor=INK)
toc2 = ParagraphStyle("toc2", fontName="Helvetica", fontSize=9.2, leading=12, leftIndent=16,
                      textColor=MUTED)


def c(text):
    """Inline code."""
    return '<font face="Courier-Bold">%s</font>' % escape(text)


def P(text, style=body):
    return Paragraph(text, style)


def B(items):
    return [Paragraph(t, bullet, bulletText="•") for t in items]


chapter_no = [0]


section_no = [0]


def chapter(title):
    chapter_no[0] += 1
    section_no[0] = 0
    t = "%d&nbsp;&nbsp;%s" % (chapter_no[0], escape(title))
    p = Paragraph(t, h1)
    p.toc = (0, "%d  %s" % (chapter_no[0], title))
    return [PageBreak(), p]


def section(title):
    section_no[0] += 1
    num = "%d.%d" % (chapter_no[0], section_no[0])
    p = Paragraph("%s&nbsp;&nbsp;%s" % (num, escape(title)), h2)
    p.toc = (1, "%s  %s" % (num, title))
    return [CondPageBreak(1.2 * inch), p]


def table(rows, widths, header=None, mono_first=True):
    """rows of (a, b[, c...]); first column code-styled when mono_first."""
    data = []
    if header:
        data.append([P(h, cellb) for h in header])
    for r in rows:
        line = []
        for i, x in enumerate(r):
            if i == 0 and mono_first:
                line.append(P(escape(x), cmd))
            else:
                line.append(P(x, cell))
        data.append(line)
    t = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1 if header else 0)
    st = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 2.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, RULE),
    ]
    first = 1 if header else 0
    if header:
        st.append(("LINEBELOW", (0, 0), (-1, 0), 1, ACCENT))
    for i in range(first, len(data), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), SHADE))
    t.setStyle(TableStyle(st))
    return t


def cmds(rows, col=1.9 * inch):
    return table(rows, [col, None])


def block(text):
    """A screen: what you type and what 11nix answers, exactly."""
    lines = text.strip("\n").split("\n")
    html = "<br/>".join(escape(l).replace(" ", "&nbsp;") for l in lines)
    t = Table([[P(html, code)]], colWidths=[None], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SHADE),
        ("LINEBEFORE", (0, 0), (0, -1), 2, ACCENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return [t, Spacer(1, 6)]


def note(text, bg=NOTE_BG):
    t = Table([[P(text, ParagraphStyle("n", parent=body, spaceAfter=0))]], colWidths=[None],
              hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return [t, Spacer(1, 7)]


def warn(text):
    return note(text, WARN_BG)


def gap(h=4):
    return Spacer(1, h)


S = []

# ---------------------------------------------------------------------------
# Contents
toc = TableOfContents()
toc.levelStyles = [toc1, toc2]
toc.dotsMinLevel = 0
S += [P("Contents", h1), toc]

# ---------------------------------------------------------------------------
S += chapter("About 11nix")
S += [
    P("11nix is a small Unix-like operating system for DEC PDP-11 computers with memory "
      "management, such as the PDP-11/23 and 11/23+. It runs on the real machine together with a "
      "QBone, a BeagleBone-based board on the Q-bus: the QBone emulates the RL02 disk 11nix boots "
      "from and the DELQA Ethernet controller 11nix uses for its network."),
    P("It gives you a Unix in the tradition of Version 7: a Bourne shell with pipes and scripts, "
      "about a hundred programs, users and passwords, and TCP/IP. People on your network can "
      "log in with telnet and look at its web pages."),
]
S += section("What it has")
S += B([
    "The V7 Bourne shell, with line editing and command history on the console.",
    "About 100 programs: " + c("ls cp mv rm cat grep sed sort tr wc head tail od dd tar ed vi "
                               "more ps kill free df du fsck date cal factor") + " and more "
    "(chapter 13 lists them all), plus Colossal Cave Adventure and an integer BASIC.",
    "Up to 14 processes. Four programs of up to 44 KB each stay in memory; the others are swapped "
    "to the disk.",
    "Users with passwords: " + c("adduser") + ", " + c("passwd") + ", " + c("su") + ".",
    "TCP/IP: a telnet server and a web server start at boot. " + c("ping") + ", " + c("dig")
    + ", " + c("htget") + ", " + c("telnet") + " and " + c("ntpdate") + " (which sets the clock "
    "from the internet at boot).",
])
S += section("What it does not have")
S += B([
    "No C compiler on the machine itself: programs are built on a PC (section 15.4).",
    "No DHCP: the address is set in a file. No https.",
    "No " + c("rm -r") + ", no " + c("test") + " or " + c("[") + " command, no " + c("expr")
    + ". Section 6.5 shows what scripts use instead.",
    "Telnet logins have no terminal of their own, so full-screen programs (" + c("vi") + ", "
    + c("more") + ") work only on the console (section 5.3).",
])
S += section("Who made it")
S += [
    P("11nix is by <b>N9TAX RetroLAB</b> (2026), which added the DEC MMU support, the DEQNA/DELQA "
      "driver and the QBone port, the telnet and web servers, users, and many fixes. It is based on "
      "<b>Fuzix</b>, the Unix-like system for small computers by Alan Cox and others "
      "(www.fuzix.org), and on the PDP-11 port of Fuzix (c) 2026 Stensat Group LLC, written for "
      "an FPGA PDP-11/40. Fuzix and 11nix are free software under the GNU General Public License "
      "version 2; the C library is under the LGPL."),
    P("This manual describes 11nix version 0.1, as of November 2026. Typed examples are copied "
      "from real sessions. What you type is shown after the " + c("#") + " prompt."),
]

# ---------------------------------------------------------------------------
S += chapter("The machine and the QBone")
S += [P("11nix needs a PDP-11 with memory management (KT11 functions: the 11/23's KDF11-A and the "
        "11/23+'s KDF11-B have it) and <b>248 KB of memory</b> (124 K words): 48 KB for the "
        "kernel, 176 KB for programs, 24 KB for the Ethernet buffers. A floating point processor "
        "is not needed.")]
S += section("The QBone configuration")
S += [P("In the QBone's web panel, CONFIGURE, make a configuration with these settings:")]
S += [table([
    ("SYSTEM", "Address width <b>18</b> (also on an 11/23+)."),
    ("MEMORY", "Off if the PDP-11 has its own 248 KB; otherwise emulate the memory."),
    ("SERIAL & CLOCK", "<b>11/23 (KDF11-A):</b> the KW11 line clock on, at <b>60 Hz</b> (11nix "
     "counts 60 ticks a second). <b>11/23+ (KDF11-B):</b> the board has its own console port, second "
     "serial port and line clock register, at the same addresses as the QBone's DL11s and KW11: "
     "turn those QBone devices off. Its clock comes from the box's power supply (section 2.2)."),
    ("NETWORK", "DELQA on."),
    ("DISKS", "RL11, drive 0, RL02, image " + c("/root/10.07_11nix/11nix.rl02") + ". The first "
     "start unpacks it from " + c("11nix.rl02.gz") + "; your files stay in " + c("11nix.rl02")
     + " after that."),
    ("BOOTSTRAP", "Automatic (the RL boot loader). The 11/23+ boots from its own ROM instead."),
], [1.3 * inch, None], header=("Panel tab", "Setting"), mono_first=False)]
S += [gap(6)]
S += note("<b>Starting the QBone configuration resets the PDP-11.</b> START in the panel power-fails "
          "the bus (its " + c("pwr") + " step). If the QBone stops while 11nix runs (the panel's "
          "STOP, a crash of the QBone program, or the BeagleBone losing power), the disk and the "
          "Ethernet vanish from the bus and 11nix halts with a bus error (section 4.4).")
S += section("The 11/23+ front panel (BA11-N)")
S += [P("On the BA11-N box of this machine:")]
S += B([
    "<b>HALT</b> must be <b>down</b>. Up, it holds the processor halted: at power-up the console "
    "shows " + c("173000") + " and the ODT prompt " + c("@") + " instead of " + c("START?") + ".",
    "The switch labeled <b>POWER</b> on this front panel switches the <b>line clock</b>: up, it "
    "grounds the clock line BEVNT. It must be <b>down</b>, or 11nix gets no clock ticks: "
    + c("sleep") + " never returns, and " + c("fsck") + " never reboots.",
])
S += section("The KDF11-B lights")
S += [P("The 11/23+ processor board has five LEDs along its top edge: four red ones that the "
        "boot ROM uses to show its progress, and a green one (D2, between the most significant red "
        "LED and the other three) that is on while the bus power is good (BDCOK). The ROM lights all four red "
        "LEDs at power-up, shows a code while it works, and turns them all off when it has booted "
        "the system. From DEC's KDF11-BA User's Guide (EK-KDFEB-UG-001), "
        "table 11-2, for the BA ROMs (23-339E2/23-340E2):")]
S += [KeepTogether([table([
    ("one sweeping", "11nix is running: its heartbeat. One of D3, D4, D5 is lit at a time, moving "
     "back and forth about four times a second. If it stops on one LED, 11nix has stopped "
     "(halt, panic or hang)."),
    ("all off", "The ROM finished and started the system. 11nix turns them off at boot, and "
     "they stay off for a moment until its clock starts."),
    ("all four on", "The ROM never ran or hung: <b>HALT switch up</b>, or the board is not in "
     "power-up mode 2. Also the state right after a reset."),
    ("D3 only", "Waiting for you to type at " + c("START?") + "."),
    ("D5 only", "CPU test failed (if it stays on)."),
    ("D4 only", "Memory test failed (if it stays on)."),
    ("D4 + D5", "Waiting for the console port to be ready to send."),
    ("D3 + D5", "The boot device reported an error (for example the RL02 not ready)."),
    ("D3 + D4", "The boot block on the disk was not valid."),
], [1.3 * inch, None], header=("Red LEDs lit", "Meaning"), mono_first=False),
    gap(4), P("The LEDs show the CPU board's display register at 17777524: bit 3 is D1, bits 2, 1, 0 "
              "are D3, D4, D5, and a 0 bit lights its LED. A program in kernel mode can write it "
              "(in ODT: " + c("17777524/") + " then a value; reading it gives the board's "
              "switches instead). A memory "
              "board with a red parity LED lights it when it detected a parity error; the ROM's "
              "memory test and every power-up clear it.", small)])]

# ---------------------------------------------------------------------------
S += chapter("Starting 11nix")
S += section("On the 11/23+ (KDF11-B with boot ROMs)")
S += [P("Start the QBone configuration, then turn the PDP-11 on (or START the configuration with "
        "the PDP-11 already on: that resets it). The ROM tests the memory, prints its size in K "
        "words, and asks what to boot. Type " + c("DL0") + " and Enter:")]
S += block("""TESTING MEMORY
0124.KW
START? DL0

Loading 11nix...
11nix version 0.1, based on FUZIX 0.5
...
PDP-11 port (c) 2026 Stensat Group LLC; DEC MMU, DEQNA/DELQA and QBone port (c) 2026 N9TAX RetroLAB
248KiB total RAM, 176KiB available to processes (14 processes max)
Enabling interrupts ... ok.
Mounting root fs (root_dev=0, rw): OK
Starting /init
qe0: DEQNA/DELQA at 174440, 08:00:2B:0A:C2:D2
network: inet 10.1.1.80  netmask 255.255.255.0  broadcast 10.1.1.255  gateway 10.1.1.1
#""")
S += section("On the 11/23 (KDF11-A) with the QBone boot loader")
S += [P("START the configuration in the QBone panel: it loads the RL boot loader into memory at "
        "10000. At the ODT prompt " + c("@") + " on the console type " + c("10000g") + ".")]
S += section("What the boot messages mean")
S += [table([
    ("0124.KW", "The ROM found 124 K words (248 KB) of memory."),
    ("248KiB total RAM ...", "11nix's view: 176 KB for programs, room for 14 processes."),
    ("Mounting root fs ... OK", "The disk is mounted read-write: it was stopped properly last time."),
    ("warning: mounting dirty file system, forcing r/o",
     "The disk was not stopped properly. It is mounted read-only; repair it (section 4.3)."),
    ("qe0: DEQNA/DELQA at 174440", "The Ethernet controller and its address."),
    ("network: inet ...", "The network is up; telnet and the web server are running."),
    ("#", "The console prompt. You are root."),
], [2.3 * inch, None], header=("Message", "Meaning"))]
S += section("The first things to do")
S += B([
    "<b>Set a password for root</b>: " + c("passwd") + ". Until you do, anyone on your network can "
    "telnet in as root.",
    "Set the network address for your LAN (section 10.1), then " + c("halt") + " and boot again.",
    "Make a login for each person who will use telnet: " + c("adduser joe \"Joe Smith\"")
    + " (chapter 5).",
])

# ---------------------------------------------------------------------------
S += chapter("Stopping, restarting and repairs")
S += section("Stopping properly")
S += [cmds([
    ("halt", "Writes everything to the disk, marks it clean, and halts the processor (it ends in "
     "ODT). " + c("reboot") + " does the same."),
    ("sync", "Writes waiting data to the disk now, but is <b>not</b> a shutdown: the disk stays "
     "marked in use."),
])]
S += [gap(6)]
S += warn("Do not just switch off, press HALT, or stop the QBone while 11nix runs. The disk is then "
          "left \"dirty\": the next boot mounts it read-only, and it needs " + c("fsck") + ".")
S += section("Booting again after a halt")
S += [P("<b>11/23+:</b> start the ROM again from ODT. First make word 2 zero (the ROM halts if it is "
        "negative), then start at 173000; the ROM asks " + c("START?") + " again:")]
S += block("""@2/000000 0
@173000G
START? DL0""")
S += [P("Turning the machine off and on, or STARTing the QBone configuration, does the same. "
        "<b>11/23:</b> START the configuration in the QBone panel (the kernel overwrote the boot "
        "loader), then " + c("10000g") + ".")]
S += section("Repairing a dirty disk")
S += [P("After a crash, a power failure or the HALT switch, 11nix says at boot:")]
S += block("""warning: mounting dirty file system, forcing r/o.
...
WARNING: the disk is READ-ONLY (not synced before the last stop).""")
S += [P("Nothing can be saved then, and the network does not start. Run " + c("fsck /dev/hd0")
        + " and answer " + c("y") + " to every question. Inodes \"not of correct type\" with mode "
        "0140777 are network sockets that were open at the stop: zap them. When fsck has repaired "
        "the disk it halts the processor; boot again (section 4.2).")]
S += block("""# fsck /dev/hd0
Checking root file system.
Filesystem was not cleanly unmounted.
Device 0 has fsize = 8064 and isize = 64. Continue? y
Pass 1: Checking inodes...
Inode 172 with mode 0140777 is not of correct type. Zap? y
Inode 174 with mode 0140777 is not of correct type. Zap? y
Free inode count in superblock is 351, should be 362. Fix? y
Pass 2: Rebuilding free list...
Rebuild free list? y
Pass 3: Checking block allocation...
Pass 4: Checking directory entries...
Pass 5: Checking link counts...
**** Root filesystem was modified, immediate reboot required.""")
S += warn("Run " + c("fsck /dev/hd0") + " only when 11nix says the disk is READ-ONLY. On a disk "
          "mounted read-write, the kernel writes its own copy of the disk's free list back "
          "over fsck's repair when fsck reboots.")
S += section("When 11nix stops by itself")
S += [table([
    ("panic: ...", "The kernel found something impossible and halted. Note the message, boot "
     "again, and repair the disk."),
    ("!xxxx yyyy and BUS ERR", "A bus error in the kernel: a device stopped answering. Usually "
     "the QBone stopped (its program crashed, or the BeagleBone rebooted), so the disk and "
     "Ethernet vanished. START the QBone configuration again, boot, repair the disk."),
    ("pid N: MMU abort ...", "Not a crash: a program used memory it does not have. It gets "
     "\"Segmentation fault\" and 11nix carries on."),
], [1.7 * inch, None], header=("Console shows", "Meaning"))]
S += [gap(5), P("If the console is not being logged, the message is lost but ODT still shows where "
                "the processor stopped: " + c("R7/") + " shows the PC (type Enter to close it). Do "
                "not type " + c("P") + " (proceed) in ODT after a crash.", body)]

# ---------------------------------------------------------------------------
S += chapter("Users and logins")
S += section("The console and telnet")
S += [P("The console always starts a root shell, with no login: whoever sits at the machine is "
        "root. If a second serial port answers at 176500 (the KDF11-B's second port), it gets a "
        "root shell too. Everyone else logs in over the network with telnet, with a name and a "
        "password from " + c("/etc/passwd") + ":")]
S += block("""$ telnet 10.1.1.80
11nix login: joe
Password:
$ id
uid=100(joe) gid=100(users)""")
S += section("Adding and changing users")
S += [cmds([
    ("adduser joe \"Joe Smith\"", "Root only. Adds the login " + c("joe") + " (lower case letters, "
     "digits, " + c("_") + " and " + c("-") + ", at most 8), with the next free user number from "
     "100, group " + c("users") + " (100) and the home directory " + c("/home/joe") + ", then asks "
     "for its password."),
    ("passwd", "Change your own password (it asks for the old one first)."),
    ("passwd joe", "Root: set joe's password without the old one."),
    ("su", "Become root (asks root's password). " + c("su joe") + " becomes joe. " + c("exit")
     + " goes back."),
    ("id, whoami, who", "Who you are; who is logged in."),
    ("write joe", "Send joe a message (type lines, then Ctrl-D)."),
], col=1.9 * inch)]
S += [gap(6), P("To remove a user, as root: delete the line from " + c("/etc/passwd") + " (with "
                + c("ed") + ", section 8.1), then the files in the home directory and the directory: "
                + c("rm /home/joe/*") + ", " + c("rmdir /home/joe") + ".")]
S += section("Logged in over telnet")
S += B([
    "Your telnet program edits the line and echoes it, so passwords show on the screen as you "
    "type them over telnet.",
    "There is no terminal: " + c("vi") + " and " + c("more") + " need the console. Use "
    + c("ed") + " and " + c("head") + "/" + c("tail") + ". Ctrl-C interrupts the running program.",
    "The shell starts in your home directory with " + c("PATH=/bin:/usr/bin") + "; it does not "
    "read a " + c(".profile") + ". " + c("exit") + " logs out.",
    "While a telnet session is open, telnetd keeps polling for input: the machine is slower "
    "for everyone else.",
])
S += section("Files and permissions")
S += [P("Each file has an owner, a group and permissions for owner, group and others: read (4), "
        "write (2), execute (1). " + c("ls -l") + " shows them; " + c("chmod 644 file") + " sets "
        "rw-r--r--, " + c("chmod 755 dir") + " rwxr-xr-x. " + c("su") + " and " + c("passwd") + " are "
        "setuid root (rwsr-xr-x): they run as root whoever starts them.")]
S += block("""# ls -l /etc
-rw-r--r--   1 root     root           21 Nov 17 00:12 group
-rw-r--r--   1 root     root           24 Nov 17 00:17 mtab
-rw-r--r--   1 root     root           56 Nov 13 02:11 netrc
-rw-r--r--   1 root     root           25 Nov 17 00:17 passwd
-rw-r--r--   1 root     root          728 Nov 13 01:59 rc
-rw-r--r--   1 root     root           21 Nov 13 02:20 resolv.conf""")
S += [P("A line of " + c("/etc/passwd") + " is " + c("name:password:uid:gid:full name:home:shell")
        + ", for example " + c("joe:8VVMJOA01yehb:100:100:Joe Smith:/home/joe:/bin/sh")
        + ". An empty password field means no password.")]

# ---------------------------------------------------------------------------
S += chapter("The shell")
S += [P("The shell is the Bourne shell of Unix Version 7. It prints " + c("#") + " for root and "
        + c("$") + " for other users, reads a command line, and runs it.")]
S += section("Keys on the console")
S += [cmds([
    ("Enter", "Run the line."),
    ("Backspace", "Erase a character (Ctrl-H and DEL both work). Ctrl-U erases the line."),
    ("Up / Down", "Bring back the last 4 commands, to run again or edit."),
    ("Left / Right", "Move in the line; typing inserts at the cursor. Ctrl-A / Ctrl-E: start / end."),
    ("Ctrl-C", "Interrupt the running program."),
    ("Ctrl-D", "End of input, for example to finish " + c("cat > file") + "."),
    ("Ctrl-S / Ctrl-Q", "Pause / resume the output. Ctrl-O throws output away until pressed again."),
], col=1.4 * inch)]
S += [gap(4), P("Keep typed lines under about 130 characters: the console's line buffer cuts them "
                "there. " + c("stty -a") + " shows the terminal settings.", small)]
S += section("Commands, wildcards and quotes")
S += [cmds([
    ("ls -l /bin/c*", "Wildcards: " + c("*") + " any characters, " + c("?") + " one, "
     + c("[abc]") + " one of these."),
    ("echo 'a * b'", "Single quotes keep everything as typed."),
    ("echo \"home is $HOME\"", "Double quotes still replace " + c("$VARIABLES") + "."),
    ("echo today is `date`", "Back quotes insert a command's output."),
    ("cmd1 ; cmd2", "One after the other."),
    ("cmd &", "In the background: the shell prints its process number and comes back at once."),
])]
S += section("Redirection and pipes")
S += [cmds([
    ("ls > list", "The output into a file (replacing it). " + c(">>") + " appends."),
    ("sort < list", "Read the input from a file."),
    ("cmd 2> errors", "Error messages into a file. " + c("2>&1") + " sends them with the output."),
    ("ls /bin | wc -l", "A pipe: the output of one program into the next."),
], col=1.6 * inch)]
S += note("In this shell " + c("^") + " is a pipe too, as in old Unix: quote it in patterns, "
          + c("grep '^root' /etc/passwd") + ".")
S += section("Variables")
S += [P(c("NAME=value") + " sets a variable (no spaces around " + c("=") + "); " + c("$NAME")
        + " uses it; " + c("export NAME") + " passes it to the programs you start. " + c("set")
        + " lists them. On the console " + c("HOME") + " is " + c("/") + " and " + c("PATH") + " is "
        + c("/bin") + ". " + c("$?") + " is the exit status of the last command (0 = success).")]
S += [P("Commands for the console shell to run at its start go into " + c("/.profile") + ". "
        "For example, " + c("more") + " in a pipe needs to know the terminal:")]
S += block("""# CTTY=/dev/tty1; export CTTY
# ls /bin | more""")
S += [CondPageBreak(2.2 * inch)]
S += section("Scripts")
S += [P("Put commands in a file and run it with " + c("sh file") + ". There is no " + c("test")
        + " command: " + c("if") + " and " + c("while") + " test the exit status of any command, and "
        + c("case") + " compares text.")]
S += block("""for f in a b; do echo $f; done
if grep -s root /etc/passwd; then echo found; else echo no; fi
case $HOME in /) echo home is root;; *) echo other;; esac""")
S += [P("The built-in commands are " + c("cd read set export readonly shift exit exec wait eval "
                                          "trap umask times break continue . :") + ".")]

# ---------------------------------------------------------------------------
S += chapter("Files and directories")
S += section("The file system")
S += [table([
    ("/bin", "All programs (" + c("PATH") + " is " + c("/bin") + ")."),
    ("/dev", "Devices: " + c("hd0") + " the RL02, " + c("tty1") + " the console, " + c("tty2")
     + " the second serial port, " + c("tty") + " your own terminal, " + c("null") + ", "
     + c("zero") + ", " + c("eth") + " the DELQA, " + c("net") + " the network."),
    ("/etc", c("passwd") + ", " + c("group") + ", " + c("rc") + " (run at boot), " + c("netrc")
     + " and " + c("resolv.conf") + " (network), " + c("mtab") + " (mounted disks)."),
    ("/home", "The users' home directories."),
    ("/tmp", "Temporary files, writable by everyone. netd keeps its buffers in "
     + c("/tmp/net.back") + "."),
    ("/usr/games", c("advent") + "; its data in " + c("/usr/games/lib") + "."),
    ("/usr/lib", c("basic/") + " (BASIC examples) and " + c("liberror.txt") + " (error messages)."),
    ("/www", "The web server's pages; " + c("index.html") + " is the home page."),
    ("/init", "The first program: it runs " + c("/etc/rc") + " and starts the shells."),
], [0.95 * inch, None], header=("Directory", "Contents"))]
S += [gap(6), P("The file system is 8000 blocks of 512 bytes (about 4 MB, " + c("df")
                + " shows how much is free) with room for 512 files. A file name has up to 30 "
                "characters. The RL02 also holds the boot block, the kernel and the swap area.")]
S += section("Working with files")
S += [cmds([
    ("ls -l", "Long list. " + c("-a") + " shows hidden files, " + c("-1") + " one per line, "
     + c("-R") + " subdirectories too, " + c("-d") + " a directory itself."),
    ("cat file, more file", "Show a file; " + c("more") + " a screen at a time (space: next page, "
     + c("q") + ": quit). On the console only."),
    ("head -20 file", "The first lines. " + c("tail -n 20 file") + " the last, " + c("tail -f")
     + " keeps following it."),
    ("cp a b, mv a b, ln a b", "Copy; move or rename; a second name for the same file."),
    ("rm file", "Delete. There is no " + c("rm -r") + ": empty a directory, then " + c("rmdir") + "."),
    ("mkdir dir", "Make a directory, one level at a time (" + c("mkdir -p") + " crashes)."),
    ("touch file", "Make an empty file, or update its time."),
    ("du, df", "Space used under a directory (in blocks); free space on the disk."),
    ("tar -cvf x.tar dir", "Pack a directory into one file. " + c("tar -tvf x.tar") + " lists it, "
     + c("tar -xvf x.tar") + " unpacks it."),
    ("cksum file", "A checksum, to check a copy."),
])]

# ---------------------------------------------------------------------------
S += chapter("Editing text")
S += [P("Two editors: " + c("ed") + ", the line editor, works everywhere (also over telnet); "
        + c("vi") + " (levee, a vi clone) is a screen editor for the console with a VT100 or "
        "ANSI terminal.")]
S += section("ed")
S += [P("ed shows the prompt " + c(":") + ". Lines are numbered from 1; " + c("$")
        + " is the last line. To add text, type " + c("a") + ", the lines, and a line with only a "
        "full stop:")]
S += block("""# ed /tmp/f
"/tmp/f", 1 lines, 2 chars
: a
hello
.
: 1,$p
x
hello
: w
"/tmp/f", 2 lines, 8 chars
: q
Really quit? y""")
S += [cmds([
    ("1,$p", "Print all lines; " + c("3p") + " line 3."),
    ("/text/", "Go to the next line containing text."),
    ("a  i  c", "Add after the current line, insert before it, change it; end with " + c(".")
     + " alone. " + c("$a") + " adds at the end."),
    ("3d  2,4d", "Delete line 3; lines 2 to 4."),
    ("s/old/new/", "Replace in the current line; " + c("1,$s/old/new/g") + " everywhere."),
    ("w  q", "Save; quit. ed asks \"Really quit?\" even after " + c("w") + ": answer " + c("y")
     + "."),
], col=1.3 * inch)]
S += section("vi (levee)")
S += [P(c("vi file") + " starts in command mode, where keys are commands. " + c("i") + ", "
        + c("a") + " or " + c("o") + " start typing text; Esc goes back to command mode. It edits "
        "files up to about 4 KB.")]
S += [cmds([
    ("h j k l, arrows", "Move. " + c("0") + " / " + c("$") + " start / end of the line, " + c("G")
     + " last line, " + c("1G") + " first."),
    ("i  a  A  o", "Type before the cursor, after it, at the end of the line, on a new line."),
    ("x  dd  3dd", "Delete a character; the line; 3 lines."),
    ("cw  r", "Change a word (type it, Esc); replace one character."),
    ("yy  p", "Copy the line; put it below."),
    ("u", "Undo."),
    ("/text  n", "Search; the next one."),
    (":wq  ZZ  :q!", "Save and quit; save and quit; quit without saving."),
], col=1.3 * inch)]

# ---------------------------------------------------------------------------
S += chapter("Processes and memory")
S += [cmds([
    ("ps", "Your processes. " + c("ps -e") + " all of them."),
    ("kill 23", "Stop process 23. " + c("kill -9 23") + " if it does not stop. " + c("killall name")
     + " by name."),
    ("free", "Memory in KB: for programs, and the swap area."),
    ("uptime", "Time since boot and the load."),
])]
S += block("""# ps -e
  PID    TTY     TIME CMD
    1      ?  00:00:00 /init
    5      ?  00:00:00 netd
    9      ?  00:00:00 telnetd
   10      ?  00:00:00 httpd
   12    tty1 00:00:00 -sh
   22    tty1 00:00:00 ps
# free
         total         used         free
Mem:       176          172            4
Swap:      616           88          528""")
S += [P("176 KB are four 44 KB banks: four programs stay in memory. With more processes 11nix "
        "swaps some to the RL02, which is slow. At most 14 processes can exist at once; netd, "
        "telnetd, httpd and the shells already use five or six.")]

# ---------------------------------------------------------------------------
S += chapter("The network")
S += section("Setting the address")
S += [P("There is no DHCP. The machine's address is in " + c("/etc/netrc") + ", the DNS server in "
        + c("/etc/resolv.conf") + ". For a LAN 10.1.1.x with the router at 10.1.1.1:")]
S += block("""# cat > /etc/netrc
ipaddr  10.1.1.80
gateway 10.1.1.1
netmask 255.255.255.0
                           (Ctrl-D here)
# echo nameserver 10.1.1.1 > /etc/resolv.conf
# halt""")
S += [P("Boot again: " + c("network: inet 10.1.1.80 ...") + " shows it is up. " + c("ifconfig")
        + " shows the settings and the DELQA's Ethernet address:")]
S += block("""# ifconfig
eth0    : up broadcast running  mtu 1500
ether: 08:00:2B:0A:C2:D2  (Ethernet)
inet 10.1.1.80  netmask 255.255.255.0  broadcast 10.1.1.255  gateway 10.1.1.1""")
S += [P("The BeagleBone itself cannot reach the PDP-11 over the DELQA; every other machine can.")]
S += section("What starts at boot")
S += [P(c("/etc/rc") + " starts " + c("netd") + " (the TCP/IP stack, which reads "
        + c("/etc/netrc") + "), " + c("telnetd") + " (port 23), " + c("httpd") + " (port 80) and "
        + c("ntpdate") + " (sets the clock from pool.ntp.org). Edit " + c("/etc/rc") + " to change "
        "that. The clock is UTC: " + c("ntpdate -s -o -6 pool.ntp.org") + " sets US Central "
        "standard time instead.")]
S += section("Network programs")
S += [cmds([
    ("ping host", "Is it there? Until Ctrl-C. Takes a name or an address."),
    ("dig name", "Look a name up in DNS."),
    ("telnet host [port]", "Log in to another machine, or talk to any TCP port."),
    ("htget http://host/path file", "Fetch a web page or file (http only)."),
    ("ntpdate -s server", "Set the clock from a time server."),
    ("tinyirc server:port nick", "A small IRC client."),
    ("echoping addr [port] [msg]", "Send a UDP echo."),
], col=2.1 * inch)]
S += section("The web server")
S += [P(c("httpd") + " serves the files under " + c("/www") + ": " + c("http://10.1.1.80/")
        + " in a browser shows " + c("/www/index.html") + ". It answers GET and HEAD, HTTP/1.0, one "
        "connection at a time. Any file you copy into " + c("/www") + " can be downloaded.")]

# ---------------------------------------------------------------------------
S += chapter("Moving files")
S += section("From a PC to 11nix")
S += [P("Serve a directory on the PC and fetch from it with " + c("htget") + ":")]
S += block("""pc$ python3 -m http.server 8000
# htget http://10.1.1.10:8000/notes.txt /tmp/notes.txt
# cksum /tmp/notes.txt""")
S += note("<b>A firewall on the PC blocks this.</b> Many Linux systems run ufw, which refuses "
          "connections from other machines. Allow the PDP-11 to reach that port, for example "
          + c("sudo ufw allow from 10.1.1.80 to any port 8000 proto tcp") + ", and remove the rule "
          "again afterwards (" + c("sudo ufw delete allow from 10.1.1.80 to any port 8000 proto tcp")
          + ").")
S += section("From 11nix to a PC")
S += [P("Copy the file into " + c("/www") + " and download it with a browser, or with "
        + c("curl -O http://10.1.1.80/notes.txt") + ". Pack several files with " + c("tar")
        + " first.")]
S += section("Over the console")
S += [P(c("rx") + " and " + c("sx") + " receive and send a file with XMODEM, if your terminal "
        "program can do XMODEM. " + c("uue") + " and " + c("uud") + " turn a file into text and "
        "back.")]
S += warn("Do not paste long text such as uuencoded files into the console: the serial port "
          "drops characters at full speed, and if the receiving program stops early, the rest of "
          "the text is run as shell commands.")

# ---------------------------------------------------------------------------
S += chapter("Games and BASIC")
S += [cmds([
    ("/usr/games/advent", "Colossal Cave Adventure. Two-word commands like " + c("go north")
     + " or " + c("get lamp") + "; " + c("quit") + " ends it."),
    ("ubasic file.bas", "Integer BASIC. Examples in " + c("/usr/lib/basic") + ": "
     + c("echo 10 | ubasic /usr/lib/basic/fib.bas") + " prints " + c("FIB(10) = 55") + "."),
    ("banner PDP", "Big letters."),
    ("cal 11 2026", "A calendar."),
    ("factor 1170", "Prime factors: " + c("1170: 2 3 3 5 13") + "."),
], col=1.7 * inch)]

# ---------------------------------------------------------------------------
S += chapter("Command reference")
S += [P("Every program in " + c("/bin") + ", alphabetically. Most print their options when given "
        "a wrong one.")]
REF = [
    ("adduser name [\"full\"]", "Add a login (root)."),
    ("banner text", "Print in big letters."),
    ("basename path [suffix]", "The last part of a path name."),
    ("cal [-jy] [[month] year]", "A calendar."),
    ("cat [file...]", "Show or join files."),
    ("chgrp group file...", "Change the group of files."),
    ("chmod [-R] mode file...", "Change permissions (octal, like 644)."),
    ("chown user[:group] file...", "Change the owner."),
    ("cksum [file...]", "CRC checksum and size."),
    ("cmp a b", "Compare two files; the first difference."),
    ("cp [-ipR] a b", "Copy files (" + c("-R") + ": directories)."),
    ("cut -c list | -f list [-d x]", "Columns or fields of each line."),
    ("date [-u]", "The date and time."),
    ("dd if= of= bs= count=", "Copy raw blocks."),
    ("df [-ik]", "Free space on mounted disks."),
    ("dig name [@server]", "DNS lookup."),
    ("dirname path", "The directory part of a path name."),
    ("du [-as] [dir]", "Disk space used, in blocks."),
    ("echo [text]", "Print text."),
    ("echoping addr [port] [msg]", "Send a UDP echo."),
    ("ed [file]", "Line editor (chapter 8)."),
    ("env [name=value] [cmd]", "Show the environment, or run a command with changes."),
    ("factor number", "Prime factors."),
    ("false, true", "Exit with status 1 / 0."),
    ("fgrep [-chlnsv] string [file]", "Search for fixed text."),
    ("free", "Memory and swap in use."),
    ("fsck /dev/hd0", "Check and repair the disk (chapter 4)."),
    ("grep [-cilnsv] pattern [file]", "Lines matching a regular expression."),
    ("groups [user]", "The groups of a user."),
    ("halt, reboot", "Stop 11nix properly."),
    ("head [-n] [file]", "The first lines (10, or " + c("-20") + ")."),
    ("hi", "Says hello (a test)."),
    ("htget url file", "Fetch a file over http."),
    ("httpd [port] [root]", "The web server (started by " + c("/etc/rc") + ")."),
    ("id", "Your user and group numbers."),
    ("ifconfig", "Network settings."),
    ("kill [-sig] pid...", "Send a signal (default: terminate)."),
    ("killall [sig] name", "Signal every process of that name."),
    ("levee, vi [file]", "Screen editor (chapter 8)."),
    ("ln a b", "Another name (hard link) for a file."),
    ("logname", "Your login name."),
    ("ls [-1CRadfiloru] [file...]", "List files."),
    ("mkdir dir", "Make a directory (" + c("-p") + " is broken)."),
    ("mkfifo name", "Make a named pipe."),
    ("mknod path type major minor", "Make a device file (root)."),
    ("more [file...]", "Page through text (console)."),
    ("mount [dev dir]", "Show or mount disks."),
    ("mv a b", "Move or rename."),
    ("netd [-d]", "The TCP/IP stack (started by " + c("/etc/rc") + ")."),
    ("ntpdate [-s] [-o hours] server", "Set the clock from a time server."),
    ("od [-bcdhovx] [file]", "Dump a file in octal, hex or characters."),
    ("passwd [user]", "Change a password."),
    ("ping host", "Send pings until Ctrl-C."),
    ("printenv [name]", "Show environment variables."),
    ("ps [-e] [-l] [-f]", "Processes."),
    ("pwd", "The current directory."),
    ("remount dev ro|rw", "Remount a disk read-only or read-write."),
    ("rm file...", "Delete files."),
    ("rmdir [-p] dir", "Delete an empty directory."),
    ("rx file, sx file", "XMODEM receive / send on the console."),
    ("sed script [file]", "Stream editor: " + c("sed s/old/new/g") + "."),
    ("seq [start] [step] end", "Count."),
    ("setdate", "Set the date and time by hand."),
    ("sh [file]", "The shell (chapter 6)."),
    ("sigtest", "A signal test program."),
    ("sleep n[s|m|h]", "Wait."),
    ("sort [-bdfimnru] [-o out] [file]", "Sort lines."),
    ("ssh", "A tiny <i>simple shell</i> from Fuzix (not secure shell)."),
    ("stty [-a] [settings]", "Terminal settings."),
    ("su [-] [user]", "Become root or another user."),
    ("sum [file]", "A 16-bit checksum."),
    ("sync", "Write waiting data to the disk."),
    ("tail [-f] [-n n] [file]", "The last lines."),
    ("tar [-cxtv] [-f archive] [file]", "Archives."),
    ("tee [-a] file", "Copy the input to a file and to the output."),
    ("telnet host [port]", "Telnet client."),
    ("telnetd [port]", "The telnet server (started by " + c("/etc/rc") + ")."),
    ("tinyirc server:port nick", "IRC client."),
    ("touch [-c] file", "Make a file or update its time."),
    ("tr [-cds] set1 [set2]", "Translate or delete characters."),
    ("ubasic [file]", "Integer BASIC."),
    ("umount dev", "Unmount a disk."),
    ("uname [-a]", "System name and version."),
    ("uniq [-cdu] [in [out]]", "Drop repeated lines."),
    ("uptime", "Time since boot, load."),
    ("uud [file], uue file", "uudecode / uuencode."),
    ("wc [-lwc] [file]", "Count lines, words, characters."),
    ("which cmd", "Where a program is."),
    ("who, whoami", "Who is logged in; who you are."),
    ("write user [tty]", "Send a message to a logged-in user."),
    ("xargs cmd", "Run a command with the words read from the input."),
    ("yes [text]", "Print text (y) forever."),
    ("/usr/games/advent", "Colossal Cave Adventure."),
]
S += [table(REF, [2.35 * inch, None], header=("Command", "What it does"))]

# ---------------------------------------------------------------------------
S += chapter("Troubleshooting")
S += [table([
    ("Console shows 173000 and @ at power-up",
     "The HALT switch is up. Put it down and turn the machine off and on, or restart the ROM "
     "(section 4.2)."),
    ("All four red LEDs stay on", "The ROM never ran: HALT up, or not power-up mode 2."),
    ("The LED sweep stops", "11nix has stopped: look at the console for a panic message or the "
     "ODT prompt " + c("@") + " (section 4.4)."),
    ("sleep never returns; fsck never reboots", "No clock ticks: the line clock switch (labeled "
     "POWER on this front panel) is up, or the QBone KW11 is off on an 11/23."),
    ("WARNING: the disk is READ-ONLY", "Not stopped properly: " + c("fsck /dev/hd0")
     + " (section 4.3)."),
    ("No \"network:\" line at boot", "The disk is read-only, or the DELQA is not on in the QBone "
     "configuration."),
    ("ping works by address, not by name", "No DNS server in " + c("/etc/resolv.conf") + "."),
    ("Can't htget from a PC", "The PC's firewall (section 11.1)."),
    ("11nix halted with !xxxx yyyy / BUS ERR", "The QBone stopped (section 4.4)."),
    ("more: CTTY not set", "Set it: " + c("CTTY=/dev/tty1; export CTTY") + " (section 6.4)."),
    ("Long command lines get cut", "The console takes about 130 characters per line."),
    ("Slow while someone uses telnet", "telnetd polls; it is slow for everyone while a session "
     "is open."),
    ("Password visible over telnet", "Your telnet program echoes what you type."),
], [2.2 * inch, None], header=("Symptom", "Cause and cure"), mono_first=False)]

# ---------------------------------------------------------------------------
S += chapter("Technical notes")
S += section("Memory")
S += [table([
    ("0x0000-0xBFFF", "The kernel (48 KB, pages 0-5)."),
    ("0xC000-0xDFFF", "A movable window (kernel page 6) onto user memory and the Ethernet buffers."),
    ("0xE000-0xFFFF", "The I/O page (page 7)."),
    ("physical 0xC000-0x37FFF", "Four 44 KB banks for programs; 24 KB above them for the DELQA."),
], [1.9 * inch, None], header=("Address", "Use"))]
S += section("The RL02 disk")
S += [table([
    ("sectors 0-3", "Boot block."),
    ("sectors 4-255", "Kernel."),
    ("sectors 256-16383", "Root file system (Fuzix format, 512-byte blocks)."),
    ("sectors 16384-20479", "Swap."),
], [1.9 * inch, None], header=("RL02 sectors (256 bytes)", "Contents"))]
S += section("Devices")
S += [table([
    ("Console", "DL11 or the KDF11-B console port at 177560, vector 60 (" + c("/dev/tty1") + ")."),
    ("Second serial port", "176500 (" + c("/dev/tty2") + "), if present."),
    ("Line clock", "177546, vector 100, 60 Hz."),
    ("Disk", "RL11 at 174400 (" + c("/dev/hd0") + ")."),
    ("Ethernet", "DEQNA/DELQA at 174440 (" + c("/dev/eth") + ")."),
], [1.9 * inch, None], header=("Device", "Address"), mono_first=False)]
S += section("Building 11nix")
S += [P("The sources are Fuzix with the PDP-11 port of codeberg.org/EtchedPixels/FUZIX pull request "
        "#1205, plus the patches in " + c("10.07_11nix/patches") + ". " + c("./build.sh") + " in "
        + c("10.07_11nix") + " clones that tree, applies the patches, builds the kernel, the "
        "programs and the disk, and writes " + c("11nix.rl02.gz") + ". It needs the patched "
        "pdp11-aout GCC from " + c("10.06_net11/toolchain") + ". " + c("11nix.ini") + " runs the "
        "disk in SIMH (" + c("pdp11 11nix.ini") + ", then " + c("telnet localhost 2323") + ").")]
S += section("Known problems")
S += B([
    c("mkdir -p") + " crashes; " + c("du") + " prints \"Not a directory\" errors for files below "
    "subdirectories; " + c("ed") + " asks \"Really quit?\" after " + c("w") + ".",
    "Sockets open at a stop stay behind as inodes of mode 0140777 until fsck zaps them.",
    "telnetd polls while a session is open, and finished sessions can leave " + c("<defunct>")
    + " processes until telnetd notices.",
    "The QBone program has crashed after hours of running; 11nix halts when it does.",
])


# ---------------------------------------------------------------------------
class Doc(BaseDocTemplate):
    def afterFlowable(self, f):
        if hasattr(f, "toc"):
            level, text = f.toc
            key = "h%d" % id(f)
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
            self.notify("TOCEntry", (level, escape(text), self.page))


def cover(canvas, doc):
    w, h = letter
    canvas.saveState()
    canvas.setFillColor(ACCENT)
    canvas.rect(0, h - 3.1 * inch, w, 3.1 * inch, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 44)
    canvas.drawString(0.9 * inch, h - 1.75 * inch, "11nix")
    canvas.setFont("Helvetica", 20)
    canvas.drawString(0.9 * inch, h - 2.3 * inch, "User's Manual")
    canvas.setFillColor(INK)
    canvas.setFont("Helvetica", 12)
    y = h - 4.0 * inch
    for line in ("A small Unix with TCP/IP for the DEC PDP-11/23 and 11/23+",
                 "with a QBone on the Q-bus",
                 "",
                 "Version 0.1  ·  November 2026"):
        canvas.drawString(0.9 * inch, y, line)
        y -= 18
    canvas.setFont("Courier", 10)
    canvas.setFillColor(MUTED)
    y = h - 5.6 * inch
    for line in ("TESTING MEMORY", "0124.KW", "START? DL0", "", "Loading 11nix...",
                 "11nix version 0.1, based on FUZIX 0.5", "...", "#"):
        canvas.drawString(0.9 * inch, y, line)
        y -= 13
    canvas.setFillColor(INK)
    canvas.setFont("Helvetica-Bold", 13)
    canvas.drawString(0.9 * inch, 1.35 * inch, "N9TAX RetroLAB")
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(MUTED)
    canvas.drawString(0.9 * inch, 1.1 * inch,
                      "Based on Fuzix by Alan Cox and others, and its PDP-11 port (c) 2026 Stensat Group LLC.")
    canvas.drawString(0.9 * inch, 0.92 * inch, "Free software under the GNU General Public License, version 2.")
    canvas.restoreState()


def page(canvas, doc):
    canvas.saveState()
    w, h = letter
    canvas.setStrokeColor(ACCENT)
    canvas.setLineWidth(1.5)
    canvas.line(doc.leftMargin, h - 0.5 * inch, w - doc.rightMargin, h - 0.5 * inch)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(doc.leftMargin, 0.45 * inch, "11nix User's Manual  ·  N9TAX RetroLAB")
    canvas.drawRightString(w - doc.rightMargin, 0.45 * inch, "%d" % doc.page)
    canvas.restoreState()


doc = Doc(OUT, pagesize=letter, leftMargin=0.85 * inch, rightMargin=0.85 * inch,
          topMargin=0.75 * inch, bottomMargin=0.75 * inch,
          title="11nix User's Manual", author="N9TAX RetroLAB",
          subject="11nix 0.1 for the PDP-11/23 and 11/23+ with a QBone")
frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
doc.addPageTemplates([PageTemplate(id="cover", frames=[frame], onPage=cover),
                      PageTemplate(id="body", frames=[frame], onPage=page)])
story = [NextPageTemplate("body"), PageBreak()] + S
doc.multiBuild(story)
print(OUT)
