#!/usr/bin/env python3
"""
Safe GPIB backup / write / verify of the R3261/R3361 correction EEPROM (0x1A0000-0x1A3FFF).

Uses the instrument's undocumented memory commands (found by the Advantest group on groups.io):
    read  word : $RMWH<hex addr>               -> 4 hex digits
    write word : $WMWH<hex addr>,<4 hex digits>
EEPROM writes need ~10 ms per word (AT28C64), so only the words that differ are written.

Commands
  backup  --out FILE            read all 16384 bytes twice, compare, save (do this first)
  write   IMAGE --backup FILE   write only the changed words in 0x0000-0x0521, checksum last,
                                then read back and verify
  verify  IMAGE                 compare the instrument's EEPROM with IMAGE
  --simulate FILE               run any command against an in-memory EEPROM seeded from FILE

Safety rules enforced by 'write':
  * IMAGE and the backup must be 16384 bytes, carry the 0x1111 marker, and have a valid checksum
  * the live EEPROM must equal the backup (so you really have the unit's own data backed up)
  * only 0x0000-0x0521 (grid, six blocks, checksum) may differ; model code and options are never touched
  * you must confirm; the checksum word is written last
"""
import argparse
import struct
import sys
import time

BASE = 0x1A0000
SIZE = 0x4000
DATA_END = 0x522          # grid + 6 blocks + checksum word
CSUM_WORDS = 0x290
CSUM_ADDR = BASE + 0x520
MARKER = 0x3FD0


class Inst:
    def __init__(self, addr):
        import pyvisa
        self.rm = pyvisa.ResourceManager()
        self.i = self.rm.open_resource(f"GPIB0::{addr}::INSTR", read_termination="\r")

    def rd(self, a):
        return int(self.i.query(f"$RMWH{a:X}").strip(), 16)

    def wr(self, a, v):
        self.i.write(f"$WMWH{a:X},{v:04X}")
        time.sleep(0.01)

    def close(self):
        try:
            self.i.control_ren(6)
        finally:
            self.rm.close()


class Fake:
    """In-memory EEPROM with the same interface (for --simulate)."""
    def __init__(self, path):
        d = open(path, "rb").read()
        self.m = {BASE + 2 * i: w for i, w in enumerate(struct.unpack(">%dH" % (len(d) // 2), d))}
        self.writes = 0

    def rd(self, a):
        return self.m[a]

    def wr(self, a, v):
        self.m[a] = v
        self.writes += 1

    def close(self):
        pass


def words(d):
    return list(struct.unpack(">%dH" % (len(d) // 2), bytes(d)))


def check_image(d, name):
    if len(d) != SIZE:
        sys.exit(f"{name}: expected {SIZE} bytes")
    if struct.unpack(">H", d[MARKER:MARKER + 2])[0] != 0x1111:
        sys.exit(f"{name}: 0x1111 marker missing")
    w = words(d)
    if sum(w[:CSUM_WORDS]) & 0xFFFF != w[CSUM_WORDS]:
        sys.exit(f"{name}: checksum invalid")


def read_all(inst, n=SIZE):
    out = bytearray()
    for i in range(0, n, 2):
        out += struct.pack(">H", inst.rd(BASE + i))
        if i % 1024 == 0:
            print(f"\r  reading 0x{i:04X}/0x{n:04X}", end="", flush=True)
    print()
    return bytes(out)


def cmd_backup(inst, a):
    first = read_all(inst)
    second = read_all(inst)
    if first != second:
        sys.exit("the two reads differ - check the GPIB connection and try again")
    open(a.out, "wb").write(first)
    print(f"saved {a.out} ({len(first)} bytes), two reads identical")


def cmd_write(inst, a):
    new = open(a.image, "rb").read()
    bak = open(a.backup, "rb").read()
    check_image(new, a.image)
    check_image(bak, a.backup)
    if new[DATA_END:] != bak[DATA_END:]:
        sys.exit("IMAGE differs from the backup outside 0x0000-0x0521 - refusing")
    print("reading live EEPROM to confirm it equals the backup ...")
    live = read_all(inst, DATA_END + (DATA_END & 1))
    if live[:DATA_END] != bak[:DATA_END]:
        sys.exit("live EEPROM does not match the backup - refusing to write")
    nw, bw = words(new), words(bak)
    diff = [i for i in range(DATA_END // 2) if nw[i] != bw[i]]
    if not diff:
        sys.exit("nothing to write")
    print(f"{len(diff)} word(s) to write:")
    for i in diff:
        print(f"  0x{BASE + 2*i:06X}: {bw[i]:04X} -> {nw[i]:04X}")
    if not a.yes and input("write these words? type YES: ") != "YES":
        sys.exit("aborted")
    csum_i = CSUM_WORDS
    for i in [d for d in diff if d != csum_i] + ([csum_i] if csum_i in diff else []):
        inst.wr(BASE + 2 * i, nw[i])
    bad = [i for i in diff if inst.rd(BASE + 2 * i) != nw[i]]
    if bad:
        sys.exit("VERIFY FAILED at " + ", ".join(f"0x{BASE + 2*i:06X}" for i in bad)
                 + " - restore from the backup with: write BACKUP --backup <current>")
    print("read-back of all written words OK")
    cs = sum(inst.rd(BASE + 2 * i) for i in range(CSUM_WORDS)) & 0xFFFF
    print(f"checksum recomputed from the instrument: 0x{cs:04X}, stored 0x{inst.rd(CSUM_ADDR):04X}")
    print("done - power-cycle the analyser to make it re-validate the data")


def cmd_verify(inst, a):
    img = open(a.image, "rb").read()
    check_image(img, a.image)
    live = read_all(inst, DATA_END + (DATA_END & 1))
    diff = [i for i in range(0, DATA_END, 2) if live[i:i + 2] != img[i:i + 2]]
    print("identical" if not diff else f"{len(diff)} word(s) differ, first at 0x{BASE + diff[0]:06X}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["backup", "write", "verify"])
    p.add_argument("image", nargs="?")
    p.add_argument("--out", default="eeprom_backup.bin")
    p.add_argument("--backup")
    p.add_argument("--an", type=int, default=27, help="analyser GPIB address")
    p.add_argument("--simulate", metavar="SEEDFILE")
    p.add_argument("--yes", action="store_true")
    a = p.parse_args()
    if a.cmd in ("write", "verify") and not a.image:
        sys.exit("IMAGE required")
    if a.cmd == "write" and not a.backup:
        sys.exit("--backup required")
    inst = Fake(a.simulate) if a.simulate else Inst(a.an)
    try:
        {"backup": cmd_backup, "write": cmd_write, "verify": cmd_verify}[a.cmd](inst, a)
    finally:
        inst.close()
    if a.simulate:
        print(f"(simulation: {inst.writes} word writes)")


if __name__ == "__main__":
    main()
