/* menu_diag.cpp: "dg" diagnostics menu - test real boards on the QBUS from the QBone

Copyright (c) 2026, N9TAX RetroLAB

Permission is hereby granted, free of charge, to any person obtaining a
copy of this software and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED.

The CPU (if there is one in the backplane) is stopped with a HALT pulse and
waits in ODT; the QBone requests the bus from its arbitrator for each DMA.
Without a CPU the first request gets no grant, and the session falls back
to DMA without arbitration.  All
tests use single-word or short block DMA through qunibusadapter->DMA()
directly, without the 50% bandwidth throttle of qunibus_c::dma().

Every result is printed as a line "@DG {json}" for the web panel, besides
readable text.  A running test stops when "q" (or ^C, or "stop") arrives
on stdin: the panel's pty does not generate SIGINT.

Commands:
  info                    bus width, I/O page, CPU HALT state
  halt 1|0                assert / release QBUS HALT
  map [blockwords]        memory map: which address blocks answer (DATI)
  iop                     I/O page scan: which registers answer, known devices
  e <addr> [n]            examine words
  d <addr> <val>          deposit a word
  march <start> <end> [patterns]   March U test, word wide
                          patterns: bit mask of data backgrounds
                          1=000000 2=052525 4=031463 8=007417 16=000377 (default 31 = all)
  loop <a> <b> [r]        scope loop: write a and b with opposite values, read both
                          back, count wrong reads; r = reads only.  Until q.
  speed                   DMA cycle time (single word and block)
  q                       quit
*/
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <unistd.h>
#include <sys/select.h>
#include <time.h>
#include <stdarg.h>
#include <math.h>
#include "mcout.h"
#include "logger.hpp"
#include "application.hpp"
#include "buslatches.hpp"
#include "pru.hpp"
#include "iopageregister.h"
#include "ddrmem.h"
#include "qunibus.h"
#include "mailbox.h"
#include "qunibusadapter.hpp"

// ---------------------------------------------------------------------------
// stop request: raw bytes on stdin while a test runs
static bool diag_stop_requested(void)
{
    fd_set fds;
    struct timeval tv = { 0, 0 };
    char buf[64];
    FD_ZERO(&fds);
    FD_SET(0, &fds);
    if (select(1, &fds, NULL, NULL, &tv) <= 0)
        return false;
    int n = read(0, buf, sizeof(buf));
    for (int i = 0; i < n; i++)
        if (buf[i] == 'q' || buf[i] == 'Q' || buf[i] == 3 || buf[i] == 's' || buf[i] == 'S')
            return true;
    return false;
}

static uint64_t now_us(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t) ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}

// Arbitration: "none" = the QBone takes the bus without asking (the CPU must be
// HALTed and kept off the bus by a dummy DMR, or absent); "client" = the
// QBone requests the bus with DMR/DMGI/SACK from the CPU's arbitrator.
static bool diag_client = false;
static bool diag_nogrant = false;   // a DMA got no bus grant: the test must stop

// A request that gets no grant stays queued for good: the PRU keeps waiting for
// DMGI, and neither switching to no-arbitration nor INIT ends it (tried on the
// real bus: the request never completes, and a new request on the same slot
// then fails an assertion in qunibusadapter). So after a lost grant every
// further DMA of the session fails at once, and the page tells the user to
// start again with "No CPU in the backplane" ticked (it sends "arb none" first).
static bool diag_broken = false;

// one DMA transaction, no throttle. false = bus timeout (no RPLY) or no grant
static bool diag_dma(uint8_t cycle, uint32_t addr, uint16_t *buf, unsigned words)
{
    dma_request_c *req = qunibus->dma_request;
    if (diag_broken)
        return false;
    if (!diag_client) {
        // no arbitration: a cycle still finishes in microseconds (or times out
        // after 8 us without RPLY); one that takes a second never will.
        qunibusadapter->DMA(*req, false, cycle, addr, buf, words);
        uint64_t t0 = now_us();
        while (!req->complete) {
            if (now_us() - t0 > 1000000 + words * 50u) {
                printf("@DG {\"ev\":\"busstuck\",\"addr\":\"%o\"}\n", addr);
                printf("A bus cycle at %o never finished: the bus is not idle (SYNC or RPLY stuck?).\n"
                       "Is the bus terminated? The CPU board normally terminates it; without a CPU\n"
                       "fit a terminator. End this session and start again.\n", addr);
                fflush(stdout);
                diag_nogrant = true;
                diag_broken = true;
                return false;
            }
            usleep(5);
        }
        return req->success;
    }
    // with arbitration: never wait forever for a grant
    qunibusadapter->DMA(*req, false, cycle, addr, buf, words);
    uint64_t t0 = now_us();
    while (!req->complete) {
        if (now_us() - t0 > 1000000) {
            printf("@DG {\"ev\":\"nogrant\",\"addr\":\"%o\"}\n", addr);
            printf("No bus grant within 1 s: no CPU in the backplane? End this session and start it\n"
                   "again with \"No CPU in the backplane\" ticked (or type \"arb none\" first).\n");
            fflush(stdout);
            diag_nogrant = true;
            diag_broken = true;
            return false;
        }
        usleep(5);
    }
    return req->success;
}

static inline bool rd(uint32_t addr, uint16_t *w)
{
    return diag_dma(QUNIBUS_CYCLE_DATI, addr, w, 1);
}

static inline bool wr(uint32_t addr, uint16_t w)
{
    return diag_dma(QUNIBUS_CYCLE_DATO, addr, &w, 1);
}

// ---------------------------------------------------------------------------
// I/O page: known registers.  Offsets from the I/O page start (0760000 in 18 bit)
struct known_dev {
    uint32_t first, last; // I/O page offsets, inclusive
    const char *name;
};
static const known_dev known_devs[] = {
    { 0000440, 0000456, "DHV11 / DHQ11 8-line serial (default 160440)" },
    { 0000100, 0000106, "DZV11 / DZQ11 serial (floating, 160100)" },
    { 0012100, 0012136, "Memory CSRs (parity / ECC memory boards, 172100)" },
    { 0012150, 0012152, "MSCP disk controller RQDX / UDA (172150)" },
    { 0012200, 0012276, "Supervisor PDR/PAR (MMU, 172200)" },
    { 0012300, 0012376, "Kernel PDR/PAR (MMU, 172300)" },
    { 0012516, 0012516, "MMU SR3 (172516)" },
    { 0012540, 0012546, "KW11-P programmable clock (172540)" },
    { 0013000, 0013776, "Boot ROM (173000)" },
    { 0014400, 0014412, "RL11 / RLV11 / RLV12 disk controller (174400)" },
    { 0014440, 0014456, "DEQNA / DELQA Ethernet (174440)" },
    { 0014500, 0014502, "TMSCP tape TK50 / TQK50 (174500)" },
    { 0015000, 0015776, "Boot ROM upper window (165000)" },
    { 0016500, 0016506, "2nd serial line: DLV11 / DLV11-J / KDF11-B SLU2 (176500)" },
    { 0016510, 0016536, "More DLV11-J lines (176510)" },
    { 0017170, 0017172, "RX11 / RXV21 floppy (177170)" },
    { 0017400, 0017416, "RK11 disk (177400)" },
    { 0017520, 0017524, "KDF11-B BCSR / PCR / display register (177520)" },
    { 0017546, 0017546, "Line clock KW11-L / LTC register (177546)" },
    { 0017560, 0017566, "Console serial line: DL11 / DLV11 / KDF11-B SLU1 (177560)" },
    { 0017572, 0017576, "MMU SR0-SR2 (177572)" },
    { 0017600, 0017676, "User PDR/PAR (MMU, 177600)" },
    { 0017700, 0017717, "CPU general registers (177700)" },
    { 0017766, 0017766, "CPU error register (177766)" },
    { 0017776, 0017776, "PSW (177776)" },
    { 0, 0, NULL }
};

static const char *known_name(uint32_t ofs)
{
    for (const known_dev *k = known_devs; k->name; k++)
        if (ofs >= k->first && ofs <= k->last)
            return k->name;
    return "unknown device";
}

// ---------------------------------------------------------------------------
// map: probe the first and last word of every block below the I/O page
// Mirror check after a map: a board that decodes fewer address lines than it
// should answers at more addresses than it has memory. Write a different tag
// into the first word of every 2 KB block that answered, read all back: a
// block holding another block's tag is the same RAM seen twice. The words
// touched are read first and put back afterwards. Returns the real size in KB.
#define MIRROR_STEP 2048u
static unsigned diag_mirrors(void)
{
    static uint32_t addr[4096];
    static uint16_t saved[4096];
    unsigned n = 0, mirrors = 0, reported = 0;
    uint32_t limit = qunibus->iopage_start_addr;
    uint16_t w;

    // every 2 KB block whose first and last words answer (same rule as the map)
    for (uint32_t a = 0; a < limit && n < 4096; a += MIRROR_STEP)
        if (rd(a, &w) && rd(a + MIRROR_STEP - 2, &w))
            addr[n++] = a;
    if (n == 0)
        return 0;
    for (unsigned i = 0; i < n; i++)
        rd(addr[i], &saved[i]);
    for (unsigned i = 0; i < n; i++)
        wr(addr[i], (uint16_t)(0140000 | i));     // tags 140000 + block number
    for (unsigned i = 0; i < n; i++) {
        rd(addr[i], &w);
        if (w != (uint16_t)(0140000 | i)) {
            mirrors++;
            unsigned j = w & 07777;
            if (reported < 20 && (w & 0170000) == 0140000 && j < n) {
                printf("%08o is the same memory as %08o\n", addr[i], addr[j]);
                printf("@DG {\"ev\":\"mirror\",\"addr\":\"%o\",\"same_as\":\"%o\"}\n", addr[i], addr[j]);
                reported++;
            } else if (reported < 20) {
                printf("%08o does not keep what was written (wrote %06o, read %06o)\n", addr[i],
                       0140000 | i, w);
                printf("@DG {\"ev\":\"mirror\",\"addr\":\"%o\",\"wrote\":\"%o\",\"read\":\"%o\"}\n", addr[i],
                       0140000 | i, w);
                reported++;
            }
        }
    }
    for (unsigned i = n; i-- > 0;)
        wr(addr[i], saved[i]);
    unsigned real_kb = (n - mirrors) * MIRROR_STEP / 1024;
    if (mirrors)
        printf("Mirror check: %u of %u blocks are mirrors: %u KB of real memory\n", mirrors, n, real_kb);
    else
        printf("Mirror check: no mirrors, %u KB of real memory\n", real_kb);
    return real_kb;
}

static void diag_map(unsigned blockwords)
{
    uint32_t limit = qunibus->iopage_start_addr;
    uint32_t blockbytes = blockwords * 2;
    uint32_t range_start = 0;
    bool in_range = false;
    unsigned nranges = 0;
    uint32_t total = 0;
    uint16_t w;

    printf("@DG {\"ev\":\"start\",\"test\":\"map\",\"limit\":\"%o\",\"block\":%u}\n", limit, blockbytes);
    for (uint32_t a = 0; a < limit; a += blockbytes) {
        if ((a % (64 * blockbytes)) == 0) {
            printf("@DG {\"ev\":\"progress\",\"pct\":%u}\n", (unsigned) ((uint64_t) a * 100 / limit));
            if (diag_stop_requested()) {
                printf("@DG {\"ev\":\"stopped\"}\n");
                return;
            }
        }
        bool present = rd(a, &w) && rd(a + blockbytes - 2, &w);
        if (present && !in_range) {
            range_start = a;
            in_range = true;
        } else if (!present && in_range) {
            printf("Memory %08o - %08o (%u KB)\n", range_start, a - 2, (a - range_start) / 1024);
            printf("@DG {\"ev\":\"range\",\"start\":\"%o\",\"end\":\"%o\",\"kb\":%u}\n", range_start, a - 2,
                   (a - range_start) / 1024);
            total += a - range_start;
            nranges++;
            in_range = false;
        }
    }
    if (in_range) {
        printf("Memory %08o - %08o (%u KB)\n", range_start, limit - 2, (limit - range_start) / 1024);
        printf("@DG {\"ev\":\"range\",\"start\":\"%o\",\"end\":\"%o\",\"kb\":%u}\n", range_start, limit - 2,
               (limit - range_start) / 1024);
        total += limit - range_start;
        nranges++;
    }
    printf("%u range(s), %u KB in all\n", nranges, total / 1024);
    unsigned real_kb = diag_mirrors();
    printf("@DG {\"ev\":\"done\",\"test\":\"map\",\"ranges\":%u,\"kb\":%u,\"real_kb\":%u}\n", nranges, total / 1024,
           real_kb);
}

// ---------------------------------------------------------------------------
// iop: every word of the I/O page; report runs of answering addresses
static void diag_iop(void)
{
    uint32_t base = qunibus->iopage_start_addr;
    uint32_t size = 0x2000; // 8 KB
    uint16_t w;
    int run_start = -1;
    unsigned nblocks = 0;

    printf("@DG {\"ev\":\"start\",\"test\":\"iop\",\"base\":\"%o\"}\n", base);
    for (uint32_t ofs = 0; ofs <= size; ofs += 2) {
        bool present = false;
        if (ofs < size) {
            if ((ofs % 0400) == 0) {
                printf("@DG {\"ev\":\"progress\",\"pct\":%u}\n", ofs * 100 / size);
                if (diag_stop_requested()) {
                    printf("@DG {\"ev\":\"stopped\"}\n");
                    return;
                }
            }
            present = rd(base + ofs, &w);
        }
        if (present && run_start < 0)
            run_start = ofs;
        // a run ends at a gap, or where the known-device name changes
        if (run_start >= 0 && (!present || strcmp(known_name(run_start), known_name(ofs)))) {
            uint32_t last = ofs - 2;
            const char *name = known_name(run_start);
            printf("%08o - %08o  %s\n", base + run_start, base + last, name);
            printf("@DG {\"ev\":\"dev\",\"start\":\"%o\",\"end\":\"%o\",\"name\":\"%s\"}\n", base + run_start,
                   base + last, name);
            nblocks++;
            run_start = present ? (int) ofs : -1;
        }
    }
    printf("@DG {\"ev\":\"done\",\"test\":\"iop\",\"blocks\":%u}\n", nblocks);
}

// ---------------------------------------------------------------------------
// March U, word wide, for one data background b (its complement is ~b):
//   M0 up/down (w0); M1 up (r0,w1,r1,w0); M2 up (r0,w1);
//   M3 down (r1,w0,r0,w1); M4 down (r1,w0)
// "0" = background b, "1" = ~b.
struct march_state {
    uint32_t start, end;    // byte addresses, inclusive, even
    uint64_t ops, ops_total;
    unsigned errors;
    unsigned timeouts;
    unsigned bitcount[16];  // errors per data bit
    unsigned blockerr[512]; // errors per 8 KB block (22 bit: 4 MB / 8 KB)
    uint16_t blockbits[512]; // which bits failed in that block
    bool stopped;
    uint64_t t0;
    uint64_t last_progress;
    int element;
    uint16_t bg;
};

#define MARCH_MAX_REPORTED 200

static void march_error(march_state &s, uint32_t addr, uint16_t expected, uint16_t found, const char *op)
{
    uint16_t diff = expected ^ found;
    s.errors++;
    for (int b = 0; b < 16; b++)
        if (diff & (1 << b))
            s.bitcount[b]++;
    if ((addr >> 13) < 512) {
        s.blockerr[addr >> 13]++;
        s.blockbits[addr >> 13] |= diff;
    }
    if (s.errors <= MARCH_MAX_REPORTED) {
        printf("ERROR at %08o: expected %06o, read %06o, bits %06o (M%d, %s)\n", addr, expected, found, diff, s.element, op);
        printf("@DG {\"ev\":\"err\",\"addr\":\"%o\",\"exp\":\"%06o\",\"got\":\"%06o\",\"diff\":\"%06o\","
               "\"elem\":%d,\"op\":\"%s\",\"bg\":\"%06o\"}\n", addr, expected, found, diff, s.element, op, s.bg);
    }
}

static void march_timeout(march_state &s, uint32_t addr)
{
    s.timeouts++;
    if (s.timeouts <= 20)
        printf("@DG {\"ev\":\"timeout\",\"addr\":\"%o\",\"elem\":%d}\n", addr, s.element);
}

static bool march_tick(march_state &s, unsigned n)
{
    s.ops += n;
    uint64_t t = now_us();
    if (t - s.last_progress > 500000) {
        s.last_progress = t;
        double secs = (t - s.t0) / 1e6;
        unsigned pct = (unsigned) (s.ops * 100 / s.ops_total);
        unsigned eta = s.ops ? (unsigned) (secs * (s.ops_total - s.ops) / s.ops) : 0;
        printf("@DG {\"ev\":\"progress\",\"pct\":%u,\"elem\":%d,\"bg\":\"%06o\",\"errors\":%u,\"eta\":%u}\n",
               pct, s.element, s.bg, s.errors, eta);
        fflush(stdout);
        if (diag_stop_requested())
            s.stopped = true;
    }
    return !s.stopped && s.timeouts < 1000 && !diag_nogrant && !diag_broken;
}

// read and compare
static inline void m_r(march_state &s, uint32_t a, uint16_t expect, const char *op)
{
    uint16_t w;
    if (!rd(a, &w))
        march_timeout(s, a);
    else if (w != expect)
        march_error(s, a, expect, w, op);
}

static inline void m_w(march_state &s, uint32_t a, uint16_t v)
{
    if (!wr(a, v))
        march_timeout(s, a);
}

static void march_background(march_state &s, uint16_t b)
{
    uint16_t z = b, o = (uint16_t) ~b;
    uint32_t a;
    s.bg = b;

    // M0: write 0 everywhere, as blocks (order does not matter)
    s.element = 0;
    {
        static uint16_t buf[256];
        for (int i = 0; i < 256; i++)
            buf[i] = z;
        for (a = s.start; a <= s.end; a += 512) {
            unsigned words = (s.end - a) / 2 + 1;
            if (words > 256)
                words = 256;
            if (!diag_dma(QUNIBUS_CYCLE_DATO, a, buf, words))
                march_timeout(s, qunibus->dma_request->qunibus_end_addr);
            if (!march_tick(s, words))
                return;
        }
    }
    // M1 up: r0 w1 r1 w0
    s.element = 1;
    for (a = s.start; a <= s.end; a += 2) {
        m_r(s, a, z, "r0");
        m_w(s, a, o);
        m_r(s, a, o, "r1");
        m_w(s, a, z);
        if (!march_tick(s, 4))
            return;
    }
    // M2 up: r0 w1
    s.element = 2;
    for (a = s.start; a <= s.end; a += 2) {
        m_r(s, a, z, "r0");
        m_w(s, a, o);
        if (!march_tick(s, 2))
            return;
    }
    // M3 down: r1 w0 r0 w1
    s.element = 3;
    for (a = s.end + 2; a > s.start;) {
        a -= 2;
        m_r(s, a, o, "r1");
        m_w(s, a, z);
        m_r(s, a, z, "r0");
        m_w(s, a, o);
        if (!march_tick(s, 4))
            return;
    }
    // M4 down: r1 w0
    s.element = 4;
    for (a = s.end + 2; a > s.start;) {
        a -= 2;
        m_r(s, a, o, "r1");
        m_w(s, a, z);
        if (!march_tick(s, 2))
            return;
    }
}

static void diag_march(uint32_t start, uint32_t end, unsigned patterns)
{
    static const uint16_t bgs[5] = { 0000000, 0052525, 0031463, 0007417, 0000377 };
    march_state s;
    memset(&s, 0, sizeof(s));
    diag_nogrant = false;
    s.start = start & ~1u;
    s.end = end & ~1u;
    if (s.end < s.start) {
        printf("@DG {\"ev\":\"fail\",\"msg\":\"end before start\"}\n");
        return;
    }
    if (s.end >= qunibus->iopage_start_addr) {
        printf("@DG {\"ev\":\"fail\",\"msg\":\"range reaches into the I/O page\"}\n");
        return;
    }
    unsigned nbg = 0;
    for (int i = 0; i < 5; i++)
        if (patterns & (1 << i))
            nbg++;
    uint64_t words = (s.end - s.start) / 2 + 1;
    s.ops_total = words * (1 + 4 + 2 + 4 + 2) * nbg;
    s.t0 = now_us();
    printf("March U %08o - %08o, %llu words, %u background(s)\n", s.start, s.end,
           (unsigned long long) words, nbg);
    printf("@DG {\"ev\":\"start\",\"test\":\"march\",\"start\":\"%o\",\"end\":\"%o\",\"words\":%llu,\"bgs\":%u}\n",
           s.start, s.end, (unsigned long long) words, nbg);
    for (int i = 0; i < 5 && !s.stopped && s.timeouts < 1000; i++)
        if (patterns & (1 << i)) {
            march_background(s, bgs[i]);
            printf("Background %06o done: %u errors so far\n", bgs[i], s.errors);
        }
    double secs = (now_us() - s.t0) / 1e6;
    printf("@DG {\"ev\":\"bits\",\"counts\":[");
    for (int b = 0; b < 16; b++)
        printf("%s%u", b ? "," : "", s.bitcount[b]);
    printf("]}\n");
    // where the errors are: runs of 8 KB blocks with the same failing bits
    printf("@DG {\"ev\":\"blocks\",\"list\":[");
    bool first = true;
    for (unsigned i = 0; i < 512;) {
        if (!s.blockerr[i]) {
            i++;
            continue;
        }
        unsigned j = i, n = 0;
        while (j < 512 && s.blockerr[j] && s.blockbits[j] == s.blockbits[i])
            n += s.blockerr[j++];
        printf("Errors %08o - %08o: %u, bits %06o\n", i << 13, (j << 13) - 2, n, s.blockbits[i]);
        printf("%s{\"start\":\"%o\",\"end\":\"%o\",\"n\":%u,\"bits\":\"%06o\"}", first ? "" : ",",
               i << 13, (j << 13) - 2, n, s.blockbits[i]);
        first = false;
        i = j;
    }
    printf("]}\n");
    const char *result = s.stopped ? "stopped" : (s.timeouts >= 1000 ? "aborted" : (s.errors || s.timeouts ? "fail" : "pass"));
    printf("March U %s: %u errors, %u bus timeouts, %.1f s\n", result, s.errors, s.timeouts, secs);
    printf("@DG {\"ev\":\"done\",\"test\":\"march\",\"result\":\"%s\",\"errors\":%u,\"timeouts\":%u,\"secs\":%.1f}\n",
           result, s.errors, s.timeouts, secs);
}


// ---------------------------------------------------------------------------
// Board tests.  Each prints @DG {"ev":"step",...} per check and a final
// @DG {"ev":"done","test":<name>,"result":"pass"|"fail"|"absent"}.
// No interrupts are enabled (IE bits stay 0): nothing would acknowledge them.

static unsigned bt_fails;

static void step(const char *test, const char *name, bool ok, const char *fmt, ...)
{
    char msg[300];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    if (!ok)
        bt_fails++;
    printf("%-4s %-28s %s\n", ok ? "OK" : "FAIL", name, msg);
    // msg must not contain quotes
    printf("@DG {\"ev\":\"step\",\"test\":\"%s\",\"name\":\"%s\",\"ok\":%d,\"msg\":\"%s\"}\n", test, name, ok, msg);
    fflush(stdout);
}

static void note(const char *test, const char *name, const char *fmt, ...)
{
    char msg[300];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    printf("     %-28s %s\n", name, msg);
    printf("@DG {\"ev\":\"step\",\"test\":\"%s\",\"name\":\"%s\",\"ok\":-1,\"msg\":\"%s\"}\n", test, name, msg);
    fflush(stdout);
}

static void bt_done(const char *test, const char *result)
{
    printf("%s: %s, %u failed check(s)\n", test, result, bt_fails);
    printf("@DG {\"ev\":\"done\",\"test\":\"%s\",\"result\":\"%s\",\"fails\":%u}\n", test, result, bt_fails);
}

// poll a register until (value & mask) == want; false on timeout. Bus timeouts count as "not yet".
static bool poll_reg(uint32_t addr, uint16_t mask, uint16_t want, unsigned timeout_ms, uint16_t *last,
                     unsigned *elapsed_us)
{
    uint64_t t0 = now_us();
    uint16_t w = 0;
    for (;;) {
        bool ok = rd(addr, &w);
        uint64_t t = now_us() - t0;
        if (ok && (w & mask) == want) {
            if (last) *last = w;
            if (elapsed_us) *elapsed_us = (unsigned) t;
            return true;
        }
        if (t > (uint64_t) timeout_ms * 1000) {
            if (last) *last = w;
            if (elapsed_us) *elapsed_us = (unsigned) t;
            return false;
        }
    }
}

// --- DHV11 (M3104).  Registers per EK-DHV11-TM-002 ch. 3.
static const char *dhv_code_name(uint8_t c)
{
    switch (c) {
    case 0201: return "pass (null code)";
    case 0203: return "self-test skipped";
    case 0211: return "PROC2 data path";
    case 0213: return "UART";
    case 0217: return "RX FIFO logic";
    case 0225: return "PROC1 to common RAM";
    case 0227: return "PROC2 to common RAM";
    case 0231: return "PROC1 internal RAM";
    case 0233: return "PROC2 internal RAM";
    case 0235: return "PROC1 ROM";
    case 0237: return "PROC2 ROM";
    }
    return "undefined error code";
}

static void diag_dhv(uint32_t csr)
{
    const char *T = "dhv";
    uint16_t w;
    bt_fails = 0;
    uint32_t rbuf = csr + 2, txchar = csr + 2, lnctrl = csr + 010;
    printf("@DG {\"ev\":\"start\",\"test\":\"dhv\",\"csr\":\"%o\"}\n", csr);
    if (!rd(csr, &w)) {
        step(T, "board answers", false, "nothing answers at %o: no DHV11 there (check its address switches)", csr);
        bt_done(T, "absent");
        return;
    }
    step(T, "board answers", true, "CSR %o = %06o", csr, w);

    // master reset + self-test (up to 2.5 s).  No other register may be
    // touched meanwhile: writes during the self-test spoil it (that is how a
    // program tells it to skip the test), and the FIFO is not ready yet.
    wr(csr, 0000040);
    unsigned us;
    bool ok = poll_reg(csr, 0000040, 0, 4000, &w, &us);
    if (ok && us < 20000) {
        // MASTER.RESET should stay set during the self-test: if it reads 0 at
        // once, wait the full self-test time before going on
        note(T, "MASTER.RESET", "read back 0 after %.3f s (CSR %06o); it should stay set while the self-test runs."
             " Waiting 3 s for the self-test anyway", us / 1e6, w);
        usleep(3000000);
        rd(csr, &w);
    } else
        step(T, "master reset / self-test", ok, ok ? "finished in %.2f s" : "MASTER.RESET still set after %.1f s",
             us / 1e6);
    if (!ok) {
        bt_done(T, "fail");
        return;
    }
    step(T, "DIAG.FAIL bit", !(w & 0020000), (w & 0020000) ? "set: the self-test failed (CSR %06o)" : "clear (CSR %06o)", w);

    // the 8 self-test words in the receive FIFO
    unsigned nwords = 0, nbad = 0;
    for (int i = 0; i < 8; i++) {
        if (!rd(csr, &w) || !(w & 0000200)) {
            break;
        }
        if (!rd(rbuf, &w))
            break;
        nwords++;
        uint8_t code = w & 0377;
        unsigned seq = (w >> 8) & 017;
        // DEC's check (EK-DHV11-TM-002 3.4.6): bits 14:12 all set and bit 0 set
        if ((w & 0170001) != 0170001) {
            step(T, "self-test word", false, "#%u = %06o (seq %u) is not a self-test code%s", i, w, seq,
                 (w & 0170001) == 0170000 ? " (bit 0 clear: a modem-status word)" : "");
            nbad++;
        } else if (!(code & 0200)) {
            note(T, "firmware ROM", "processor %u, version %u (word %06o, seq %u)", (code >> 1) & 1, (code >> 2) & 037,
                 w, seq);
        } else if (code == 0201 || code == 0305) {
            // null code: pass (DEC's example also accepts 305)
        } else if (code == 0203) {
            note(T, "self-test word", "%06o (seq %u): self-test skipped", w, seq);
        } else {
            step(T, "self-test word", false, "%06o (seq %u): code %03o = %s", w, seq, code, dhv_code_name(code));
            nbad++;
        }
    }
    step(T, "self-test report", nwords == 8 && nbad == 0, "%u of 8 words, %u error code(s)", nwords, nbad);
    // drain anything left
    for (int i = 0; i < 256 && rd(csr, &w) && (w & 0000200); i++)
        rd(rbuf, &w);

    // per-line internal loopback, single-character mode, 9600 8N1 (reset default)
    static const uint8_t chars[2] = { 0125, 0252 };
    unsigned lines_ok = 0;
    for (unsigned n = 0; n < 8; n++) {
        bool line_ok = true;
        char why[120] = "";
        wr(csr, n);                       // IND.ADDR = n, IEs off
        if (rd(csr, &w) && (w & 017) != n)
            note(T, "line select", "wrote line %u to CSR<3:0>, read back %u (CSR %06o)", n, w & 017, w);
        wr(lnctrl, 0000204);              // MAINT=10 local loopback, RX.ENA
        for (int k = 0; k < 2 && line_ok; k++) {
            uint8_t c = chars[k];
            wr(csr, n);
            wr(txchar, 0100000 | c);
            if (!poll_reg(csr, 0100000, 0100000, 200, &w, NULL)) {
                snprintf(why, sizeof(why), "character %03o never accepted (CSR %06o)", c, w);
                line_ok = false;
                break;
            }
            if (!poll_reg(csr, 0000200, 0000200, 200, &w, NULL)) {
                snprintf(why, sizeof(why), "character %03o sent, nothing received", c);
                line_ok = false;
                break;
            }
            rd(rbuf, &w);
            uint16_t want = 0100000 | (n << 8) | c;
            if (w != want) {
                snprintf(why, sizeof(why), "sent %03o, received %06o, expected %06o", c, w, want);
                line_ok = false;
            }
        }
        wr(csr, n);
        wr(lnctrl, 0);                    // back to normal
        for (int i = 0; i < 16 && rd(csr, &w) && (w & 0000200); i++)
            rd(rbuf, &w);
        if (line_ok)
            lines_ok++;
        char nm[40];
        snprintf(nm, sizeof(nm), "line %u loopback", n);
        step(T, nm, line_ok, line_ok ? "125 and 252 came back" : "%s", why);
    }
    bt_done(T, bt_fails ? "fail" : "pass");
}

// --- DLV11 (M7940): RCSR, RBUF, XCSR, XBUF.  No maintenance loopback on the M7940.
static void diag_dlv(uint32_t csr)
{
    const char *T = "dlv";
    uint16_t w, x;
    bt_fails = 0;
    uint32_t rcsr = csr, rbuf = csr + 2, xcsr = csr + 4, xbuf = csr + 6;
    printf("@DG {\"ev\":\"start\",\"test\":\"dlv\",\"csr\":\"%o\"}\n", csr);
    if (!rd(rcsr, &w)) {
        step(T, "board answers", false, "nothing answers at %o (check the A3-A12 address jumpers)", csr);
        bt_done(T, "absent");
        return;
    }
    bool all = rd(rbuf, &x) && rd(xcsr, &x);
    step(T, "board answers", all, "RCSR %o = %06o", rcsr, w);
    if (!all) {
        bt_done(T, "fail");
        return;
    }
    // empty the receiver
    rd(rbuf, &x);
    rd(xcsr, &w);
    step(T, "transmitter ready", (w & 0200) != 0, "XCSR = %06o%s", w, (w & 0200) ? "" : " (XMIT RDY should be set: is the UART getting its baud clock?)");
    step(T, "XCSR unused bits", (w & 0177476) == 0, "%06o", w & 0177476);

    // Transmit timing. The UART is double buffered: a character loaded into an idle UART moves to the
    // shift register at once and XMIT RDY comes straight back, so one character proves nothing. Send a
    // burst back to back: from the 2nd character on, RDY only returns when the previous one has been
    // shifted out, so the time between RDY edges is one character time.
    usleep(300000);                       // let anything still shifting finish (one char at 50 baud = 220 ms)
    const unsigned nburst = 10;
    uint64_t t_first = 0, t_last = 0;
    bool tx_ok = true;
    for (unsigned i = 0; i < nburst && tx_ok; i++) {
        wr(xbuf, 0125 + i);
        if (!poll_reg(xcsr, 0200, 0200, 300, &w, NULL))
            tx_ok = false;
        else if (i == 1)
            t_first = now_us();
        else if (i == nburst - 1)
            t_last = now_us();
    }
    double char_ms = 0;
    if (tx_ok) {
        double per = (t_last - t_first) / (double) (nburst - 2);
        char_ms = per / 1000;
        // 10 bits = start + 8 data + 1 stop; 11 = 2 stop bits (or 7 data + parity + 2 stop)
        static const unsigned std[] = { 50, 75, 110, 134, 150, 300, 600, 1200, 1800, 2000, 2400, 3600, 4800, 7200,
                                        9600, 19200, 38400, 0 };
        unsigned best[2] = { 0, 0 };          // nearest standard rate at 10 and at 11 bits per character
        double err[2] = { 1e9, 1e9 };
        for (unsigned k = 0; k < 2; k++) {
            double baud = (10 + k) * 1e6 / per;
            for (int i = 0; std[i]; i++) {
                double e = fabs(baud - std[i]) / std[i];
                if (e < err[k]) {
                    err[k] = e;
                    best[k] = std[i];
                }
            }
        }
        bool eleven = err[1] < err[0];
        bool close = err[eleven] < 0.06;
        char fit[100] = "";
        if (eleven)
            snprintf(fit, sizeof(fit), "; 11 bits per character (2 stop bits?) fits better: %u baud", best[1]);
        step(T, "transmitter", close, "a character takes %.2f ms (timed over %u back-to-back characters): %u baud at"
             " 10 bits per character, nearest standard %u%s%s", char_ms, nburst, (unsigned) (10e6 / per + 0.5),
             best[0], fit, close ? "" : "; more than 6 percent off any standard rate: check the baud-rate generator"
             " crystal (5.0688 MHz)");
    } else
        step(T, "transmitter", false, "XMIT RDY did not come back within 300 ms after loading XBUF: the UART is not shifting characters out. Check its baud clock (baud-rate generator chip and crystal) and its supply voltages");

    // receiver: a loopback plug (pin 2 to 3) brings each character back. The burst above overran it: empty it.
    unsigned rx_ms = tx_ok ? (unsigned) (3 * char_ms) + 30 : 30;
    usleep(rx_ms * 1000);
    for (int i = 0; i < 4 && rd(rcsr, &w) && (w & 0200); i++)
        rd(rbuf, &x);
    bool rx_seen = false, rx_ok = true;
    char rxmsg[160] = "";
    for (unsigned i = 0; i < 4 && tx_ok; i++) {
        uint16_t c = i & 1 ? 0252 : 0125;
        wr(xbuf, c);
        if (!poll_reg(xcsr, 0200, 0200, 300, &w, NULL))
            break;
        if (poll_reg(rcsr, 0200, 0200, rx_ms, &w, NULL)) {
            rx_seen = true;
            rd(rbuf, &x);
            if ((x & 0377) != c || (x & 0170000)) {
                rx_ok = false;
                snprintf(rxmsg, sizeof(rxmsg), "sent %03o, RBUF %06o%s%s%s", c, x,
                         (x & 040000) ? " overrun" : "", (x & 020000) ? " framing error" : "",
                         (x & 010000) ? " parity error" : "");
            }
        } else if (rx_seen) {
            rx_ok = false;
            snprintf(rxmsg, sizeof(rxmsg), "character %03o never came back (earlier ones did)", c);
        }
    }
    if (!rx_seen)
        note(T, "receiver", "nothing received: fit a loopback plug (pin 2 to pin 3) to test it. If it still"
             " receives nothing on a DEC M7940, check that BK1 and BL1 are linked in this backplane slot (its receive clock goes through them)");
    else
        step(T, "receiver (loopback plug)", rx_ok, rx_ok ? "every character came back" : "%s", rxmsg);
    bt_done(T, bt_fails ? "fail" : "pass");
}

// --- RLV12 (M8061) / RLV11: CS, BA, DA, MP, BAE.  EK-RLV12-UG-002 ch. 4.
static void diag_rlv(uint32_t csr)
{
    const char *T = "rlv";
    uint16_t w;
    bt_fails = 0;
    uint32_t cs = csr, ba = csr + 2, da = csr + 4, mp = csr + 6, bae = csr + 010;
    printf("@DG {\"ev\":\"start\",\"test\":\"rlv\",\"csr\":\"%o\"}\n", csr);
    if (!rd(cs, &w)) {
        step(T, "board answers", false, "nothing answers at %o: no RL controller there", csr);
        bt_done(T, "absent");
        return;
    }
    qunibus->init();                  // INIT: CRDY set, BA/DA/BAE cleared
    usleep(10000);
    rd(cs, &w);
    step(T, "controller ready after INIT", (w & 0200) != 0, "CS = %06o%s%s", w, (w & 1) ? ", drive ready" : ", no drive ready",
         (w & 0100000) ? ", error bits set" : "");
    static const uint16_t pats[4] = { 0177777, 0125252, 0052525, 0000000 };
    const char *names[2] = { "BA register", "DA register" };
    uint32_t regs[2] = { ba, da };
    for (int r = 0; r < 2; r++) {
        bool ok = true;
        char why[100] = "";
        for (int i = 0; i < 4; i++) {
            uint16_t p = pats[i];
            wr(regs[r], p);
            rd(regs[r], &w);
            uint16_t mask = r == 0 ? 0177776 : 0177777;   // BA bit 0 is "usually written as 0"
            if ((w & mask) != (p & mask)) {
                ok = false;
                snprintf(why, sizeof(why), "wrote %06o, read %06o", p, w);
                break;
            }
        }
        step(T, names[r], ok, ok ? "177777 125252 052525 000000 read back" : "%s", why);
    }
    if (rd(bae, &w)) {
        wr(bae, 077);
        rd(bae, &w);
        uint16_t c;
        rd(cs, &c);
        bool ok = (w & 077) == 077 && ((c >> 4) & 3) == 3;
        step(T, "BAE register (22-bit)", ok, "wrote 77: BAE %06o, CS<5:4> = %o", w, (c >> 4) & 3);
        wr(bae, 0);
    } else
        note(T, "BAE register", "no BAE at %o: the controller is in 18-bit mode (or an RLV11)", bae);
    // CS bits without starting a command (CRDY written as 1), IE kept 0
    wr(cs, 0001676);
    rd(cs, &w);
    step(T, "CS register", (w & 0001676) == 0001676, "wrote 001676, read %06o", w);
    wr(cs, 0000200);

    // Get Status on each drive: with no drive the controller ends with OPI after ~550 ms
    for (unsigned d = 0; d < 4; d++) {
        wr(da, 0000003);
        wr(cs, 0000004 | (d << 8));            // function 2 = get status, CRDY=0 starts it
        unsigned us;
        bool done = poll_reg(cs, 0200, 0200, 2000, &w, &us);
        rd(cs, &w);                            // first read after completion may be 0
        uint16_t st = 0;
        char nm[40];
        snprintf(nm, sizeof(nm), "get status, drive %u", d);
        if (!done) {
            step(T, nm, false, "the controller never finished (CRDY stays 0)");
            continue;
        }
        if ((w & 0100000) && ((w >> 10) & 017) == 1)
            note(T, nm, "no drive (operation incomplete after %.0f ms): the controller works", us / 1000.0);
        else if (!(w & 0100000)) {
            rd(mp, &st);
            note(T, nm, "drive answers: status %06o (%s, %s, heads %s)", st, (st & 0200) ? "RL02" : "RL01",
                 (st & 010) ? "heads out" : "heads home", (st & 1) ? "lock on" : "not locked");
        } else
            note(T, nm, "error: CS %06o after %.0f ms", w, us / 1000.0);
    }
    qunibus->init();
    bt_done(T, bt_fails ? "fail" : "pass");
}

// ---------------------------------------------------------------------------
// loop: keep accessing two addresses, for a scope.  Pick two addresses that
// differ in one address bit, and that bit's line toggles on every cycle.
// "rw" (default): write a and b with opposite values (swapped each pass), read
// both back and count the reads that come back wrong.  If a and b are really the
// same memory, every read of a returns b's value.  "r": reads only, nothing is
// written.  Runs until "q".
static void diag_loop(uint32_t a, uint32_t b, bool write)
{
    uint64_t n = 0, erra = 0, errb = 0, timeouts = 0;
    uint16_t lasta = 0, lastb = 0, expa = 0, expb = 0;
    uint64_t t0 = now_us(), tlast = t0, ttext = t0, nlast = 0;
    uint16_t w;

    diag_nogrant = false;
    printf("@DG {\"ev\":\"start\",\"test\":\"loop\",\"a\":\"%o\",\"b\":\"%o\",\"mode\":\"%s\"}\n", a, b,
           write ? "rw" : "r");
    printf("Looping on %08o and %08o (%s). q stops.\n", a, b,
           write ? "write both, read both back" : "reads only");
    fflush(stdout);
    for (;;) {
        if (write) {
            uint16_t v = (n & 1) ? 0177777 : 0;
            if (!wr(a, v)) timeouts++;
            if (!wr(b, (uint16_t) ~v)) timeouts++;
            if (!rd(a, &w)) timeouts++;
            else if (w != v) { erra++; lasta = w; expa = v; }
            if (!rd(b, &w)) timeouts++;
            else if (w != (uint16_t) ~v) { errb++; lastb = w; expb = (uint16_t) ~v; }
        } else {
            if (!rd(a, &w)) timeouts++;
            if (!rd(b, &w)) timeouts++;
        }
        n++;
        if (diag_nogrant || diag_broken)
            break;
        if ((n & 63) == 0) {
            uint64_t t = now_us();
            if (t - tlast >= 500000) {
                unsigned rate = (unsigned) ((n - nlast) * 1000000 / (t - tlast));
                tlast = t;
                nlast = n;
                printf("@DG {\"ev\":\"loop\",\"n\":%llu,\"rate\":%u,\"erra\":%llu,\"errb\":%llu,\"to\":%llu,"
                       "\"expa\":\"%06o\",\"lasta\":\"%06o\",\"expb\":\"%06o\",\"lastb\":\"%06o\"}\n",
                       (unsigned long long) n, rate, (unsigned long long) erra, (unsigned long long) errb,
                       (unsigned long long) timeouts, expa, lasta, expb, lastb);
                if (t - ttext >= 5000000) {
                    ttext = t;
                    printf("%llu passes, %u per second; wrong reads: %llu at %08o, %llu at %08o; %llu bus timeouts\n",
                           (unsigned long long) n, rate, (unsigned long long) erra, a, (unsigned long long) errb, b,
                           (unsigned long long) timeouts);
                }
                fflush(stdout);
                if (diag_stop_requested())
                    break;
            }
        }
    }
    double secs = (now_us() - t0) / 1e6;
    printf("Loop ended after %llu passes (%.0f s): wrong reads %llu at %08o, %llu at %08o; %llu bus timeouts\n",
           (unsigned long long) n, secs, (unsigned long long) erra, a, (unsigned long long) errb, b,
           (unsigned long long) timeouts);
    printf("@DG {\"ev\":\"done\",\"test\":\"loop\",\"n\":%llu,\"erra\":%llu,\"errb\":%llu,\"to\":%llu,\"secs\":%.1f}\n",
           (unsigned long long) n, (unsigned long long) erra, (unsigned long long) errb,
           (unsigned long long) timeouts, secs);
}

// ---------------------------------------------------------------------------
static void diag_speed(void)
{
    uint16_t w;
    static uint16_t buf[256];
    const int n = 2000;
    uint64_t t0 = now_us();
    for (int i = 0; i < n; i++)
        rd(0, &w);
    uint64_t t1 = now_us();
    for (int i = 0; i < 200; i++)
        diag_dma(QUNIBUS_CYCLE_DATI, 0, buf, 256);
    uint64_t t2 = now_us();
    double single = (double) (t1 - t0) / n;
    double block = (double) (t2 - t1) / (200 * 256);
    printf("Single-word DATI: %.1f us per word; 256-word block: %.2f us per word\n", single, block);
    printf("@DG {\"ev\":\"speed\",\"single_us\":%.1f,\"block_us\":%.2f}\n", single, block);
}

// ---------------------------------------------------------------------------
void application_c::menu_diag(const char *menu_code)
{
    bool ready = false;
    bool show_help = true;
    char *s_choice;
    char s_opcode[256], s_param[4][256];
    int n_fields;
    bool halted = false;

    hardware_startup(pru_c::PRUCODE_EMULATION);
    buslatches.output_enable(true);
    qunibusadapter->enabled.set(true);
    // Bus timeouts are results here, not trouble: keep the adapter from logging a
    // "DMA failed" WARNING for each one (an I/O page scan would print thousands)
    unsigned saved_log_level = *qunibusadapter->log_level_ptr;
    *qunibusadapter->log_level_ptr = LL_ERROR;
    ddrmem->set_range(0x7fffffff, 0);         // the QBone answers no memory itself

    // Stop a running CPU: a HALT pulse drops it into ODT, where it stays (waiting for the
    // console) after HALT is released.  The QBone then requests the bus from the CPU's
    // arbitrator (DMR/DMGI/SACK).  Taking the bus without arbitration while the CPU
    // is held in HALT failed: the KDF11-B in halt mode still makes bus cycles, and
    // about 1 in 20 DMA cycles timed out.  Without a CPU nothing grants the bus:
    // "arb none" first (the page sends it for "No CPU in the backplane").
    qunibus->set_halt(true);
    usleep(100000);
    qunibus->set_halt(false);
    halted = false;
    qunibus->set_cpu_bus_activity(1);
    diag_client = true;
    qunibus->set_arbitrator_active(true);

    diag_broken = false;
    printf("@DG {\"ev\":\"ready\",\"aw\":%d,\"iopage\":\"%o\",\"halt\":%d,\"arb\":\"client\"}\n",
           qunibus->addr_width, qunibus->iopage_start_addr, halted);

    while (!ready) {
        if (show_help && !script_active()) {
            show_help = false;
            printf("\nDiagnostics: the CPU waits in ODT, the QBone requests the bus and tests by DMA.\n");
            printf("info                     Bus width, I/O page, HALT\n");
            printf("halt 1|0                 Assert / release QBUS HALT\n");
            printf("map [words]              Memory map (probe blocks of <words>, default 256)\n");
            printf("iop                      I/O page scan: registers that answer\n");
            printf("e <addr> [n]             Examine [octal]\n");
            printf("d <addr> <val>           Deposit [octal]\n");
            printf("march <start> <end> [p]  March U memory test [octal]; p = background mask 1..31\n");
            printf("dhv [csr]                DHV11 test: self-test report, loopback on 8 lines (760440)\n");
            printf("dlv [csr]                DLV11 test: registers, baud rate, loopback plug (776500)\n");
            printf("rlv [csr]                RLV11/RLV12 test: registers, get status per drive (774400)\n");
            printf("loop <a> <b> [r]         Scope loop: write/read a and b over and over [octal]; r = reads only\n");
            printf("speed                    DMA cycle time\n");
            printf("arb none|client          Bus arbitration: none (CPU HALTed/absent) or request from CPU\n");
            printf("cpubus 0|1               0 = keep a HALTed CPU off the bus with a dummy DMR\n");
            printf("q                        Quit (a running test stops on q)\n");
        }
        s_choice = getchoice(menu_code);
        n_fields = sscanf(s_choice, "%s %s %s %s %s", s_opcode, s_param[0], s_param[1], s_param[2],
                          s_param[3]);
        if (n_fields <= 0)
            continue;
        if (!strcasecmp(s_opcode, "q")) {
            ready = true;
        } else if (!strcasecmp(s_opcode, "info")) {
            printf("@DG {\"ev\":\"info\",\"aw\":%d,\"iopage\":\"%o\",\"halt\":%d,\"arb\":\"%s\"}\n",
                   qunibus->addr_width, qunibus->iopage_start_addr, halted, diag_client ? "client" : "none");
        } else if (!strcasecmp(s_opcode, "halt") && n_fields == 2) {
            halted = atoi(s_param[0]) != 0;
            qunibus->set_halt(halted);
            printf("@DG {\"ev\":\"halt\",\"halt\":%d}\n", halted);
        } else if (!strcasecmp(s_opcode, "arb") && n_fields == 2) {
            diag_client = !strcasecmp(s_param[0], "client");
            qunibus->set_arbitrator_active(diag_client);
            printf("@DG {\"ev\":\"arb\",\"mode\":\"%s\"}\n", diag_client ? "client" : "none");
        } else if (!strcasecmp(s_opcode, "cpubus") && n_fields == 2) {
            qunibus->set_cpu_bus_activity(atoi(s_param[0]) != 0);
            printf("@DG {\"ev\":\"cpubus\",\"on\":%d}\n", atoi(s_param[0]) != 0);
        } else if (!strcasecmp(s_opcode, "map")) {
            unsigned bw = 256;
            if (n_fields >= 2)
                bw = strtoul(s_param[0], NULL, 10);
            if (bw < 1)
                bw = 1;
            diag_map(bw);
        } else if (!strcasecmp(s_opcode, "iop")) {
            diag_iop();
        } else if (!strcasecmp(s_opcode, "e") && n_fields >= 2) {
            uint32_t addr;
            unsigned n = 1;
            uint16_t w;
            qunibus->parse_addr(s_param[0], &addr);
            if (n_fields >= 3)
                n = strtoul(s_param[1], NULL, 8);
            for (unsigned i = 0; i < n && i < 256; i++, addr += 2) {
                if (rd(addr, &w)) {
                    printf("%08o: %06o\n", addr, w);
                    printf("@DG {\"ev\":\"exam\",\"addr\":\"%o\",\"val\":\"%06o\"}\n", addr, w);
                } else {
                    printf("%08o: bus timeout\n", addr);
                    printf("@DG {\"ev\":\"exam\",\"addr\":\"%o\",\"timeout\":1}\n", addr);
                }
            }
        } else if (!strcasecmp(s_opcode, "d") && n_fields == 3) {
            uint32_t addr;
            uint16_t w;
            qunibus->parse_addr(s_param[0], &addr);
            qunibus->parse_word(s_param[1], &w);
            bool ok = wr(addr, w);
            printf("%08o <- %06o%s\n", addr, w, ok ? "" : ": bus timeout");
            printf("@DG {\"ev\":\"deposit\",\"addr\":\"%o\",\"val\":\"%06o\",\"timeout\":%d}\n", addr, w, !ok);
        } else if (!strcasecmp(s_opcode, "march") && n_fields >= 3) {
            uint32_t start, end;
            unsigned patterns = 31;
            qunibus->parse_addr(s_param[0], &start);
            qunibus->parse_addr(s_param[1], &end);
            if (n_fields >= 4)
                patterns = strtoul(s_param[2], NULL, 10) & 31;
            if (!patterns)
                patterns = 31;
            diag_march(start, end, patterns);
        } else if (!strcasecmp(s_opcode, "dhv") || !strcasecmp(s_opcode, "dlv") || !strcasecmp(s_opcode, "rlv")) {
            // default CSRs, relative to the I/O page
            uint32_t addr = qunibus->iopage_start_addr + (!strcasecmp(s_opcode, "dhv") ? 0000440 :
                            !strcasecmp(s_opcode, "dlv") ? 0016500 : 0014400);
            if (n_fields >= 2)
                qunibus->parse_addr(s_param[0], &addr);
            diag_nogrant = false;
            if (!strcasecmp(s_opcode, "dhv"))
                diag_dhv(addr);
            else if (!strcasecmp(s_opcode, "dlv"))
                diag_dlv(addr);
            else
                diag_rlv(addr);
        } else if (!strcasecmp(s_opcode, "speed")) {
            diag_speed();
        } else if (!strcasecmp(s_opcode, "loop") && n_fields >= 3) {
            uint32_t a, b;
            qunibus->parse_addr(s_param[0], &a);
            qunibus->parse_addr(s_param[1], &b);
            diag_loop(a & ~1u, b & ~1u, !(n_fields >= 4 && !strcasecmp(s_param[2], "r")));
        } else {
            printf("Unknown command \"%s\"!\n", s_choice);
            show_help = true;
        }
        fflush(stdout);
    }
    *qunibusadapter->log_level_ptr = saved_log_level;
    qunibusadapter->enabled.set(false);
    qunibus->set_cpu_bus_activity(1);
    qunibus->set_arbitrator_active(false);
    // the CPU stays in ODT (or HALTed, after "halt 1")
    buslatches.output_enable(false);
    hardware_shutdown();
}
