#!/usr/bin/env python3
"""
Verify the analyser's level accuracy after the correction table has been written.

Uses the same bench and the same setup as r3261_measure.py (keep both files in one folder):
  generator -> precision 10 dB pad -> splitter common port; arm A -> E4418 + 8481A; arm B -> analyser
  (same pad and cables as during 'track').  tracking.json (from 'track') supplies the splitter ratio R(f)
  so that the true level at the analyser is  P_true = P_meter(arm A) + R(f).

For every frequency and attenuator setting it prints and saves (verify_results.csv):
  meter, true level, analyser reading, error = analyser - true  (positive = analyser reads high),
  and the error relative to 30 MHz at the same setting (this is what the table corrects).

Examples
  python r3261_verify.py --loss 14 --settle 5                     # 10 dB attenuation, default points
  python r3261_verify.py --loss 14 --atts 0,10,20 --settle 5
  python r3261_verify.py --freqs 30,2000,3000,3600 --zero-r       # ignore splitter ratio
  python r3261_verify.py --simulate
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r3261_measure as m   # Real / Sim bench classes


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--an", type=int, default=27)
    p.add_argument("--g8642", type=int, default=1)
    p.add_argument("--g8671", type=int, default=26)
    p.add_argument("--mg3700", type=int, default=23, help="Anritsu MG3700A GPIB address")
    p.add_argument("--lo-gen", choices=["mg3700a", "8642a"], default="mg3700a")
    p.add_argument("--split", type=int, default=2000,
                   help="frequencies below this (MHz) use the MG3700A (VSG, up to 3 GHz), the rest the 8671B "
                        "(use e.g. --split 2700 to run 2000-2600 MHz on the MG3700A as a cross-check)")
    p.add_argument("--pm", type=int, default=18)
    p.add_argument("--loss", type=float, default=14.0, help="generator-to-analyser loss estimate, dB")
    p.add_argument("--level", type=float, default=-20.0, help="target level at the analyser, dBm")
    p.add_argument("--ref", type=float, default=-10.0, help="analyser reference level, dBm")
    p.add_argument("--atts", default="10", help="comma list of attenuator settings, e.g. 10 or 0,10,20")
    p.add_argument("--freqs", default="30,2000,2600,3000,3300,3600", help="comma list, MHz")
    p.add_argument("--tracking", default="tracking.json")
    p.add_argument("--smooth-r", type=int, default=1, metavar="N",
                   help="smooth the splitter ratio R(f) with an N-point moving mean (same as in 'measure')")
    p.add_argument("--zero-r", action="store_true", help="ignore the splitter ratio (meter reads the true level)")
    p.add_argument("--sweep-wait", type=float, default=1.0)
    p.add_argument("--avg", type=int, default=5)
    p.add_argument("--settle", type=float, default=5.0)
    p.add_argument("--span", type=float, default=2.0, help="analyser span, MHz (RBW stays 100 kHz)")
    p.add_argument("--peaks", type=int, default=3, help="peak searches per sweep; the highest reading is kept")
    p.add_argument("--sim-noise", type=float, default=0.01)
    p.add_argument("--out", default="verify_results.csv")
    p.add_argument("--model", help="analyser model under test, e.g. R3261A (prompted if omitted)")
    p.add_argument("--serial", help="analyser serial number (prompted if omitted)")
    p.add_argument("--quiet", action="store_true", help="show less on screen (the log file still gets every detail)")
    a = p.parse_args()
    a.cmd = "verify"
    model, serial = m.ask_unit(a)
    m.start_log(a, model, serial)

    freqs = [int(x) for x in a.freqs.split(",")]
    atts = [int(x) for x in a.atts.split(",")]
    if m.REF_MHZ not in freqs:
        freqs.insert(0, m.REF_MHZ)
        print(f"added {m.REF_MHZ} MHz as reference point")

    R = {}
    if not a.zero_r:
        try:
            R = m.smooth_r({int(k): v for k, v in json.load(open(a.tracking)).items()}, a.smooth_r)
        except FileNotFoundError:
            sys.exit(f"{a.tracking} not found: run 'track' first, or use --zero-r")
        missing = [f for f in freqs if f not in R]
        if missing:
            sys.exit(f"no splitter ratio for {missing} MHz in {a.tracking}; "
                     "use frequencies from the tracking run or --zero-r")
    else:
        R = {f: 0.0 for f in freqs}

    results = {}                       # (att, f) -> (meter, true, indicated)
    lo = "MG3700A" if a.lo_gen == "mg3700a" else "8642"
    split = a.split if lo == "MG3700A" else 1050 + 1
    groups = [(lo, [f for f in freqs if f < split]), ("8671", [f for f in freqs if f >= split])]
    m.PLAN = [(g, fl) for g, fl in groups if fl]            # tells the bench which generators to open
    b = m.Sim(a) if a.simulate else m.Real(a)
    for gen, fl in groups:
        if not fl:
            continue
        b.pause(f"Connect the {gen} generator to the splitter input; sensor on arm A, analyser "
                f"on arm B (10 dB pad on the splitter common port)")
        for f in fl:
            b.source(gen, f, a.level)
            pa = b.meter(f)
            true = pa + R[f]
            for att in atts:
                ind = b.analyser(f, att, a.ref)
                results[(att, f)] = (pa, true, ind)
                mk = getattr(b, "last_mf", None)
                mk_txt = f"  marker {mk:.3f} MHz" if mk is not None else ""
                print(f"  {f:5d} MHz  att {att:2d} dB  meter {pa:8.3f}  true {true:8.3f}  "
                      f"analyser {ind:8.3f}  error {ind - true:+.3f} dB{mk_txt}")
    b.sources_off()

    rows = []
    for att in atts:
        ref_err = results[(att, m.REF_MHZ)][2] - results[(att, m.REF_MHZ)][1]
        print(f"\nattenuator {att} dB   (error at {m.REF_MHZ} MHz = {ref_err:+.3f} dB)")
        print("  MHz    meter     true  analyser   error  rel.30MHz")
        for f in sorted(freqs):
            pa, true, ind = results[(att, f)]
            err = ind - true
            rel = err - ref_err
            print(f"{f:5d} {pa:8.3f} {true:8.3f} {ind:9.3f} {err:+7.3f} {rel:+9.3f}")
            rows.append((att, f, round(pa, 3), round(true, 3), round(ind, 3), round(err, 3), round(rel, 3)))
        rels = [r[6] for r in rows if r[0] == att and r[1] != m.REF_MHZ]
        if rels:
            print(f"  worst relative to 30 MHz: {max(rels, key=abs):+.3f} dB")
    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["att_db", "freq_mhz", "meter_dbm", "true_dbm", "analyser_dbm", "error_db", "error_rel30_db"])
        w.writerows(rows)
    tagged_out = m.tagged(a.out)
    import shutil
    shutil.copyfile(a.out, tagged_out)
    print(f"\nwrote {a.out} and {tagged_out}")


if __name__ == "__main__":
    main()
