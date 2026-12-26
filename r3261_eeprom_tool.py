#!/usr/bin/env python3
"""
Offline tool for the Advantest R3261/R3361 frequency-correction EEPROM image
(16384 bytes, CPU address 0x1A0000-0x1A3FFF, big-endian 16-bit words).

Layout (derived from firmware analysis):
  0x0000-0x0147  frequency grid, 41 entries x 8 bytes: (MHz, 0.1 Hz) as two int32
                 0 Hz, 9 kHz, 20 kHz, 10 MHz, 30 MHz, 100..3600 MHz in 100 MHz steps
  0x0148 + 164*k six correction blocks, k = 0..5 = input attenuator 0,10,...,50 dB
                 41 signed int32 words per block, one per grid point, unit 0.001 dB
                 value is ADDED to the displayed level (positive raises the reading)
  0x0520         16-bit checksum: sum of the 0x290 big-endian words from 0x0000
  0x3FD0         0x1111 marker = "new format" (41 words per block)
  0x3FE0         model code (long), e.g. 0x0003261B = R3261B

Commands
  check   IMAGE                       validate and summarise the image
  patch   IN OUT --csv FILE           apply measured errors, fix checksum
  diff    A B                         list differing 16-bit words
  writelist ORIG NEW                  list words to type in via debug mode
  split   IMAGE                       write even-byte / odd-byte chip images

CSV for patch: header  att_db,freq_mhz,e_db   (new = old - round(1000*e_db))
           or header   att_db,freq_mhz,value_mdb   (absolute value, 0.001 dB)
e_db = (indicated - true) error relative to the reference, in dB.
"""
import argparse
import csv
import struct
import sys

SIZE = 0x4000
BLOCK0 = 0x148
STRIDE = 164
NPTS = 41
NBLOCKS = 6
CSUM_WORDS = 0x290
CSUM_OFF = 0x520
MARKER_OFF = 0x3FD0
MODEL_OFF = 0x3FE0
BASE = 0x1A0000


def load(path):
    d = bytearray(open(path, "rb").read())
    if len(d) != SIZE:
        sys.exit(f"{path}: expected {SIZE} bytes, got {len(d)}")
    return d


def checksum(d):
    words = struct.unpack(">%dH" % CSUM_WORDS, bytes(d[:CSUM_WORDS * 2]))
    return sum(words) & 0xFFFF


def stored_checksum(d):
    return struct.unpack(">H", d[CSUM_OFF:CSUM_OFF + 2])[0]


def fix_checksum(d):
    d[CSUM_OFF:CSUM_OFF + 2] = struct.pack(">H", checksum(d))


def grid_index(freq_mhz):
    if freq_mhz < 100 or freq_mhz % 100:
        raise ValueError(f"{freq_mhz} MHz is not a grid point (100 MHz steps from 100)")
    i = freq_mhz // 100 + 4
    if not 5 <= i < NPTS:
        raise ValueError(f"{freq_mhz} MHz is outside the grid")
    return i


def val_off(block, idx):
    return BLOCK0 + STRIDE * block + 4 * idx


def get_val(d, block, idx):
    return struct.unpack(">i", d[val_off(block, idx):val_off(block, idx) + 4])[0]


def set_val(d, block, idx, v):
    d[val_off(block, idx):val_off(block, idx) + 4] = struct.pack(">i", v)


def cmd_check(a):
    d = load(a.image)
    marker = struct.unpack(">H", d[MARKER_OFF:MARKER_OFF + 2])[0]
    model = struct.unpack(">I", d[MODEL_OFF:MODEL_OFF + 4])[0]
    cs, st = checksum(d), stored_checksum(d)
    print(f"size       : {len(d)} bytes")
    print(f"marker     : 0x{marker:04X} ({'new format' if marker == 0x1111 else 'NOT new format'})")
    print(f"model code : 0x{model:08X}")
    print(f"checksum   : computed 0x{cs:04X}, stored 0x{st:04X} -> {'OK' if cs == st else 'MISMATCH'}")
    freqs = ["0Hz", "9k", "20k", "10M", "30M"] + [str((i - 4) * 100) for i in range(5, NPTS)]
    for k in range(NBLOCKS):
        vals = [get_val(d, k, i) for i in range(NPTS)]
        last_nonzero = max((i for i, v in enumerate(vals) if v), default=0)
        print(f"block {k} ({k*10:2d} dB att): last non-zero point = {freqs[last_nonzero]} MHz; "
              f"30 MHz = {vals[4]}; 2600 = {vals[30]}; 3600 = {vals[40]}")
    return 0 if cs == st else 1


def cmd_patch(a):
    d = load(a.input)
    rows = []
    with open(a.csv, newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames:
            rd.fieldnames = [c.strip().lower() for c in rd.fieldnames]
        cols = rd.fieldnames or []
        if "e_db" in cols:
            mode = "e"
        elif "value_mdb" in cols:
            mode = "v"
        else:
            sys.exit("CSV needs columns att_db,freq_mhz and e_db or value_mdb")
        for r in rd:
            rows.append(r)
    lo_mhz, hi_mhz = (int(x) for x in a.range.split("-"))
    changes = []
    for r in rows:
        att = float(r["att_db"])
        if att % 10 or not 0 <= att <= 50:
            sys.exit(f"bad att_db {att}")
        k = int(att // 10)
        fmhz = int(float(r["freq_mhz"]))
        idx = grid_index(fmhz)
        if not a.force and not lo_mhz <= fmhz <= hi_mhz:
            sys.exit(f"{fmhz} MHz is outside {lo_mhz}-{hi_mhz} MHz (use --range or --force to override)")
        old = get_val(d, k, idx)
        new = old - round(1000 * float(r["e_db"])) if mode == "e" else round(float(r["value_mdb"]))
        if abs(new) > 20000 and not a.force:
            sys.exit(f"refusing |value| > 20 dB: block {k}, {fmhz} MHz -> {new} (use --force)")
        set_val(d, k, idx, new)
        changes.append((k, fmhz, old, new))
    fix_checksum(d)
    open(a.output, "wb").write(d)
    print(f"{len(changes)} values changed; checksum now 0x{stored_checksum(d):04X}")
    for k, f, o, n in changes:
        print(f"  block {k} ({k*10} dB) {f:4d} MHz: {o:6d} -> {n:6d}  (0x{(BASE + val_off(k, grid_index(f))):06X})")
    return 0


def words(d):
    return struct.unpack(">%dH" % (len(d) // 2), bytes(d))


def cmd_diff(a):
    x, y = words(load(a.a)), words(load(a.b))
    n = 0
    for i, (p, q) in enumerate(zip(x, y)):
        if p != q:
            print(f"0x{BASE + 2*i:06X}: {p:04X} -> {q:04X}")
            n += 1
    print(f"{n} word(s) differ")
    return 0


def cmd_writelist(a):
    x, y = words(load(a.orig)), words(load(a.new))
    print("ADRS(hex)  WRITE(hex)   [debug mode: SHIFT + BK SP, WRITE ONLY]")
    n = 0
    for i, (p, q) in enumerate(zip(x, y)):
        if p != q:
            print(f"{BASE + 2*i:06X}     {q:04X}")
            n += 1
    print(f"{n} word(s) to write. Write the checksum word (0x{BASE + CSUM_OFF:06X}) last.")
    return 0


def cmd_split(a):
    d = load(a.image)
    stem = a.image.rsplit(".", 1)[0]
    open(stem + "_even_bytes.bin", "wb").write(d[0::2])
    open(stem + "_odd_bytes.bin", "wb").write(d[1::2])
    print("wrote", stem + "_even_bytes.bin (high byte of each word, 8192 bytes)")
    print("wrote", stem + "_odd_bytes.bin (low byte of each word, 8192 bytes)")
    print("Which of these goes to U81 or U86 must be confirmed against the board.")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("check"); c.add_argument("image"); c.set_defaults(f=cmd_check)
    c = s.add_parser("patch"); c.add_argument("input"); c.add_argument("output")
    c.add_argument("--csv", required=True); c.add_argument("--force", action="store_true")
    c.add_argument("--range", default="2700-3600", help="allowed MHz range for patched rows, e.g. 100-3600")
    c.set_defaults(f=cmd_patch)
    c = s.add_parser("diff"); c.add_argument("a"); c.add_argument("b"); c.set_defaults(f=cmd_diff)
    c = s.add_parser("writelist"); c.add_argument("orig"); c.add_argument("new"); c.set_defaults(f=cmd_writelist)
    c = s.add_parser("split"); c.add_argument("image"); c.set_defaults(f=cmd_split)
    a = p.parse_args()
    sys.exit(a.f(a))


if __name__ == "__main__":
    main()
