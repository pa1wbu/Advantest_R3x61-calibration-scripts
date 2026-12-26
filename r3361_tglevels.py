#!/usr/bin/env python3
"""
Does the R3361 TG level control still work at every frequency? (ALC saturation test)

Same bench as r3361_tgflat.py (keep both files in one folder): TG OUTPUT -> cable -> 6 dB pad -> E4418 + 8481A.
At each test frequency the TG is stepped through several levels (default 0, -1, -2, -3, -4 dBm: these are
1 dB steps of the ALC; the 5 dB relay pads only come into play from -5 dBm) and the meter is read.

  step error = (TG output at level L - TG output at the first level) - (L - first level)
  about 0 dB  -> the ALC holds the level at this frequency: the output follows the setting
  clearly > 0 -> the output does NOT follow the setting: the loop is out of range (no gain/drive left)
                 at that frequency, so the output is whatever the chain can deliver

Examples
  python r3361_tglevels.py --pad 6
  python r3361_tglevels.py --pad 6 --freqs 30,1000,2000,2500,2800,2900,3000,3100,3300,3500,3600
  python r3361_tglevels.py --simulate
"""
import argparse
import csv
import sys
import time

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import r3361_tgflat as t

FREQS = [30, 1000, 2000, 2500, 2800, 2900, 3000, 3100, 3300, 3500, 3600]


class SimLevels(t.Sim):
    """Level-control model: the ALC follows the setting until the chain runs out of output (about -3 dBm above 2.9 GHz)."""
    def __init__(self, a):
        super().__init__(a)
        self.set = 0.0

    def meter(self, f_mhz):
        cap = 0.5 if f_mhz < 2900 else -3.0 - 11.0 * (f_mhz - 2900) / 700.0
        return min(self.set, cap) - 6.0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--an", type=int, default=27)
    p.add_argument("--pm", type=int, default=18)
    p.add_argument("--pad", type=float, default=6.0, help="pad loss, dB")
    p.add_argument("--levels", default="0,-1,-2,-3,-4", help="TG levels to set, dBm")
    p.add_argument("--freqs", default=",".join(str(f) for f in FREQS))
    p.add_argument("--settle", type=float, default=1.5, help="seconds after each frequency change")
    p.add_argument("--lsettle", type=float, default=0.7, help="seconds after each level change")
    p.add_argument("--zs", default="ZS")
    p.add_argument("--tg-level", default="TGL{dbm:g}DB")
    p.add_argument("--out", default="tglevels.csv")
    a = p.parse_args()
    a.level = 0.0
    freqs = [float(x) for x in a.freqs.split(",")]
    levels = [float(x) for x in a.levels.split(",")]

    b = SimLevels(a) if a.simulate else t.Bench(a)
    if not a.simulate:
        input(f"\n>> Connect TG OUTPUT -> cable -> {a.pad:g} dB pad -> power sensor. Press Enter ")
        if b.an.query("TG?").strip()[-1:] != "1":
            b.an.write("TG")
            time.sleep(1.0)
            if b.an.query("TG?").strip()[-1:] != "1":
                sys.exit("the TG did not switch on: press the TG key by hand")
    rows = []
    print("   MHz  " + "  ".join(f"{L:+6.1f}dBm" for L in levels) + "   | step error vs first level (dB)")
    for f in freqs:
        b.set_cf(f, a.zs)
        time.sleep(0 if a.simulate else a.settle)
        tg = []
        for L in levels:
            if a.simulate:
                b.set = L
            else:
                b.an.write(a.tg_level.format(dbm=L))
                time.sleep(a.lsettle)
            tg.append(b.meter(f) + a.pad)
        err = [(tg[i] - tg[0]) - (levels[i] - levels[0]) for i in range(len(levels))]
        rows.append([f] + [round(x, 3) for x in tg] + [round(x, 3) for x in err[1:]])
        print(f"{f:7.0f} " + "  ".join(f"{x:8.2f}" for x in tg) + "   | " + "  ".join(f"{x:+5.2f}" for x in err[1:]))
    if not a.simulate:
        b.an.write(a.tg_level.format(dbm=levels[0]))
        print(f"\nTG level set back to {levels[0]:g} dBm; switch the TG off (TG key) and restore the span when done")
    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["freq_mhz"] + [f"tg_dbm_at_{L:g}" for L in levels] + [f"step_err_{L:g}" for L in levels[1:]])
        w.writerows(rows)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
