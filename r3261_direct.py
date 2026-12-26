#!/usr/bin/env python3
"""
Independent level check WITHOUT the splitter: power sensor and analyser are connected one after the other
to the output of the 10 dB pad. The pad stays where it always was, at the end of the generator cable.

  generator -> cable -> precision 10 dB pad -> [ sensor (pass 1) via an N(f)-N(f) barrel | analyser (pass 2) ]

For every generator group (MG3700A for low frequencies, 8671B for high frequencies) the script
  1. asks you to connect the SENSOR to the cable end and reads the power meter at every frequency,
     then repeats the first frequency once more (shows how well the generator reproduces its level),
  2. asks you to swap in the ANALYSER (same cable end, do not touch anything else) and reads the analyser
     at every frequency and attenuator setting, then repeats the first reading.
error = analyser - meter (positive = analyser reads high); rel.30MHz = error minus the error at 30 MHz.

No tracking.json is needed. Expected uncertainty: mismatch between sensor and analyser input,
about +-0.2 dB (the 10 dB pad keeps the source match good), plus the reproducibility printed per group.

Examples
  python r3261_direct.py --loss 11 --model R3361B --serial 12345678
  python r3261_direct.py --loss 11 --atts 20 --freqs 30,2000,3000,3600
  python r3261_direct.py --simulate
"""
import argparse
import csv
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r3261_measure as m   # Real / Sim bench classes

DEFAULT_FREQS = "30,700,2000,2600,2700,2800,2900,3000,3100,3200,3300,3400,3500,3600"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--an", type=int, default=27)
    p.add_argument("--g8642", type=int, default=1)
    p.add_argument("--g8671", type=int, default=26)
    p.add_argument("--mg3700", type=int, default=23, help="Anritsu MG3700A GPIB address")
    p.add_argument("--lo-gen", choices=["mg3700a", "8642a"], default="mg3700a")
    p.add_argument("--split", type=int, default=2000, help="below this MHz: MG3700A (VSG, up to 3 GHz), else 8671B")
    p.add_argument("--pm", type=int, default=18)
    p.add_argument("--loss", type=float, default=11.0,
                   help="generator-to-analyser loss, dB (generator cable plus 10 dB pad; no splitter here)")
    p.add_argument("--level", type=float, default=-20.0, help="target level at the analyser, dBm")
    p.add_argument("--ref", type=float, default=-10.0, help="analyser reference level, dBm")
    p.add_argument("--atts", default="0,20,30,40,50", help="comma list of attenuator settings")
    p.add_argument("--freqs", default=DEFAULT_FREQS, help="comma list, MHz (any frequencies; 30 is added)")
    p.add_argument("--sweep-wait", type=float, default=1.0)
    p.add_argument("--avg", type=int, default=5)
    p.add_argument("--settle", type=float, default=5.0)
    p.add_argument("--span", type=float, default=2.0)
    p.add_argument("--peaks", type=int, default=3)
    p.add_argument("--sim-noise", type=float, default=0.01)
    p.add_argument("--out", default="direct_results.csv")
    p.add_argument("--model", help="analyser model under test")
    p.add_argument("--serial", help="analyser serial number")
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args()
    a.cmd = "direct"
    model, serial = m.ask_unit(a)
    m.start_log(a, model, serial)

    freqs = sorted({int(x) for x in a.freqs.split(",")} | {m.REF_MHZ})
    atts = [int(x) for x in a.atts.split(",")]
    lo = "MG3700A" if a.lo_gen == "mg3700a" else "8642"
    split = a.split if lo == "MG3700A" else 1050 + 1
    groups = [(lo, [f for f in freqs if f < split]), ("8671", [f for f in freqs if f >= split])]
    groups = [(g, fl) for g, fl in groups if fl]
    m.PLAN = list(groups)
    b = m.Sim(a) if a.simulate else m.Real(a)
    if a.simulate:
        b.pos = "B"                       # simulator: meter sees the true level, no splitter ratio

    meter, ind, notes = {}, {}, []
    for gen, fl in groups:
        b.sources_off()
        b.pause(f"PASS 1 ({gen}): generator -> cable -> 10 dB pad -> POWER SENSOR (no splitter; the pad stays at "
                f"the end of the generator cable; use an N(f)-N(f) barrel for the sensor if needed)")
        for f in fl:
            b.source(gen, f, a.level)
            meter[f] = b.meter(f)
            print(f"  {f:5d} MHz  meter {meter[f]:8.3f} dBm")
        b.source(gen, fl[0], a.level)
        again = b.meter(fl[0])
        d1 = again - meter[fl[0]]
        notes.append(f"{gen}: meter repeat at {fl[0]} MHz after the pass: {d1:+.3f} dB")
        print(f"  {notes[-1]}")
        b.sources_off()
        b.pause(f"PASS 2 ({gen}): remove the sensor, connect the ANALYSER to the pad output. "
                f"Leave the generator, the generator cable and the pad as they are")
        for f in fl:
            b.source(gen, f, a.level)
            for att in atts:
                ind[(att, f)] = b.analyser(f, att, a.ref)
                print(f"  {f:5d} MHz  att {att:2d} dB  meter {meter[f]:8.3f}  analyser {ind[(att, f)]:8.3f}  "
                      f"error {ind[(att, f)] - meter[f]:+.3f} dB")
        b.source(gen, fl[0], a.level)
        again = b.analyser(fl[0], atts[0], a.ref)
        d2 = again - ind[(atts[0], fl[0])]
        notes.append(f"{gen}: analyser repeat at {fl[0]} MHz, {atts[0]} dB: {d2:+.3f} dB")
        print(f"  {notes[-1]}")
    b.sources_off()

    rows = []
    for att in atts:
        ref_err = ind[(att, m.REF_MHZ)] - meter[m.REF_MHZ]
        print(f"\nattenuator {att} dB   (error at {m.REF_MHZ} MHz = {ref_err:+.3f} dB)")
        print("  MHz    meter  analyser   error  rel.30MHz")
        for f in freqs:
            err = ind[(att, f)] - meter[f]
            rel = err - ref_err
            print(f"{f:5d} {meter[f]:8.3f} {ind[(att, f)]:9.3f} {err:+7.3f} {rel:+9.3f}")
            rows.append((att, f, round(meter[f], 3), round(ind[(att, f)], 3), round(err, 3), round(rel, 3)))
        rels = [r[5] for r in rows if r[0] == att and r[1] != m.REF_MHZ]
        if rels:
            print(f"  worst relative to 30 MHz: {max(rels, key=abs):+.3f} dB")
    print("\nreproducibility of the two passes:")
    for n in notes:
        print("  " + n)
    print("The sensor/analyser mismatch adds about +-0.2 dB at the highest frequencies.")
    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["att_db", "freq_mhz", "meter_dbm", "analyser_dbm", "error_db", "error_rel30_db"])
        w.writerows(rows)
    tagged_out = m.tagged(a.out)
    shutil.copyfile(a.out, tagged_out)
    print(f"\nwrote {a.out} and {tagged_out}")


if __name__ == "__main__":
    main()
