#!/usr/bin/env python3
"""
R3361A/B tracking-generator flatness with the power meter (no splitter, no second analyser).

  R3361 TG OUTPUT -> cable -> precision 10 dB pad -> E4418 + 8481A

The analyser is put in ZERO SPAN and its centre frequency is stepped; the tracking generator then
outputs a CW signal at the centre frequency (confirmed with the power meter; --probe repeats the check). At each frequency the
power meter is read (cal factor set per frequency) and the TG output level = meter reading + pad loss.
Results: table, CSV and (if matplotlib is installed) a PNG, relative to the first point at/above 30 MHz.

GPIB codes used (instruction manual, Table 7-2, pages 7-8 and 7-18; Table 7-3 gives the example TGL-25DB):
  ZS          zero span                     SPM?   -> 3 = zero span
  TG / TG?    TG on (the TG key) / state    TG?    -> 1 = ON, 0 = OFF   (the script sends TG only if TG? says 0)
  TGL-10DB    TG output level, dBm          TGL?   -> level
The codes come from the instruction manual and were confirmed on an R3361B; --probe is still a quick sanity check.
With --manual the script does not touch the TG: you switch it on and set the level at the front panel.

Examples
  python r3361_tgflat.py --probe                       # 3 test frequencies: does the TG follow CF?
  python r3361_tgflat.py --level -10                   # default point list, TG on and set to -10 dBm over GPIB
  python r3361_tgflat.py --level 0 --start 1800 --stop 3600 --step 20
  python r3361_tgflat.py --simulate
Run the level series by hand: one run at 0, -1, -2, -3, -4 dBm (1 dB steps are ALC steps; 5 dB steps switch relays).
Level: use --level 0 (TG 0 dBm = about -10 dBm at the meter). The 8481A reads down to -30 dBm and the top of the band
sags 13 dB or more, so lower TG levels would fall below the sensor range there. The pad is for match, not protection.
"""
import argparse
import csv
import math
import os
import sys
import time

DEFAULT_FREQS = [10, 30, 100, 200, 300, 500, 700, 1000, 1300, 1600, 1800, 1900, 2000, 2050, 2100, 2150,
                 2200, 2250, 2300, 2400, 2500, 2600, 2700, 2800, 2850, 2900, 2950, 3000, 3100, 3200,
                 3300, 3400, 3500, 3600]
REF_MHZ = 30


class Bench:
    def __init__(self, a):
        import pyvisa
        rm = pyvisa.ResourceManager()
        op = lambda addr: rm.open_resource(f"GPIB0::{addr}::INSTR")
        self.an = op(a.an)
        self.an.read_termination = "\r"
        self.pm = op(a.pm)
        self.an.timeout = 10000
        self.pm.timeout = 30000
        try:                                    # the internal 30 MHz cal signal switches the input away
            if self.an.query("CL?").strip()[-1:] == "1":
                self.an.write("CLF")
        except Exception as exc:
            print("note: CL? query failed:", exc)
        for cmd in ("*CLS", "INIT:CONT OFF", "TRIG:SOUR IMM", "UNIT1:POW DBM", "SENS1:AVER:COUN 16"):
            self.pm.write(cmd)

    def set_cf(self, f_mhz, zs_cmd):
        self.an.write(f"CF{f_mhz:g}MZ")
        self.an.write(zs_cmd)

    def meter(self, f_mhz):
        self.pm.write(f"SENS1:FREQ {f_mhz:g}MHZ")
        return float(self.pm.query("READ?"))


class Sim:
    """Rough model of what was seen on the HP plots: flat to 2 GHz, +9 dB bump at 2.2 GHz, roll-off above 2.9 GHz."""
    def __init__(self, a):
        self.f = 30.0
        self.level = a.level

    def set_cf(self, f_mhz, zs_cmd):
        self.f = f_mhz

    def meter(self, f_mhz):
        f = self.f
        shape = -0.8 * f / 2000.0
        if f >= 2000:
            shape += 9.0 * math.exp(-((f - 2200) / 180.0) ** 2) + 3.0 * (f > 2000) * (f < 2800)
        if f > 2900:
            shape -= 3.5 + 11.0 * (f - 2900) / 700.0
        return self.level + shape - 10.0 + 0.02 * (hash(round(f)) % 5 - 2)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--probe", action="store_true", help="only 3 frequencies (30, 2200, 3300 MHz) to check the setup")
    p.add_argument("--an", type=int, default=27)
    p.add_argument("--pm", type=int, default=18)
    p.add_argument("--level", type=float, default=-10.0, help="TG level you set (dBm); label only")
    p.add_argument("--pad", type=float, default=10.0, help="pad loss added to the meter reading, dB")
    p.add_argument("--freqs", help="comma list, MHz (overrides start/stop/step)")
    p.add_argument("--start", type=float)
    p.add_argument("--stop", type=float)
    p.add_argument("--step", type=float, default=50.0)
    p.add_argument("--settle", type=float, default=1.5, help="seconds after each frequency change")
    p.add_argument("--zs", default="ZS", help="analyser zero-span command (manual Table 7-2)")
    p.add_argument("--manual", action="store_true", help="do not send TG commands: set TG on and level by hand")
    p.add_argument("--tg-level", default="TGL{dbm:g}DB", help="GPIB template for the TG level (manual Table 7-3: TGL-25DB)")
    p.add_argument("--out", default="tgflat.csv")
    a = p.parse_args()

    if a.probe:
        freqs = [30, 2200, 3300]
    elif a.freqs:
        freqs = [float(x) for x in a.freqs.split(",")]
    elif a.start is not None and a.stop is not None:
        n = int(round((a.stop - a.start) / a.step))
        freqs = [a.start + i * a.step for i in range(n + 1)]
    else:
        freqs = DEFAULT_FREQS

    b = Sim(a) if a.simulate else Bench(a)
    if not a.simulate:
        if a.manual:
            input(f"\n>> On the R3361: switch the TG ON and set its level to {a.level:g} dBm.\n"
                  f">> Connect TG OUTPUT -> cable -> {a.pad:g} dB pad -> power sensor. Press Enter ")
        else:
            input(f"\n>> Connect TG OUTPUT -> cable -> {a.pad:g} dB pad -> power sensor. Press Enter ")
            state = b.an.query("TG?").strip()
            print(f"TG? -> {state!r}")
            if state[-1:] != "1":
                b.an.write("TG")                     # same as pressing the TG key
                time.sleep(1.0)
                state = b.an.query("TG?").strip()
                print(f"sent TG; TG? -> {state!r}")
                if state[-1:] != "1":
                    sys.exit("the TG did not switch on: press the TG key by hand and use --manual")
            b.an.write(a.tg_level.format(dbm=a.level))
            time.sleep(1.0)
            print(f"sent {a.tg_level.format(dbm=a.level)}; TGL? -> {b.an.query('TGL?').strip()!r}")
            print(f"SPM? (3 = zero span) will be checked after the first frequency step")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    rows = []
    for f in freqs:
        b.set_cf(f, a.zs)
        time.sleep(0 if a.simulate else a.settle)
        if not a.simulate and f == freqs[0]:
            print(f"CF? -> {b.an.query('CF?').strip()!r}   SPM? -> {b.an.query('SPM?').strip()!r}  (3 = zero span)")
        pm = b.meter(f)
        tg = pm + a.pad
        rows.append([f, round(pm, 3), round(tg, 3)])
        print(f"{f:8.1f} MHz   meter {pm:8.3f} dBm   TG {tg:8.3f} dBm")
    if not a.simulate:
        b.set_cf(freqs[0], a.zs)
        time.sleep(a.settle)
        again = b.meter(freqs[0])
        print(f"repeat of the first point: {again:.3f} dBm (was {rows[0][1]:.3f}) -> {again - rows[0][1]:+.3f} dB")

    ref = next((r for r in rows if r[0] >= REF_MHZ), rows[0])
    print(f"\nrelative to {ref[0]:g} MHz (TG {ref[2]:.2f} dBm); spec: +-0.7 dB up to 1 GHz, +-2.0 dB overall")
    print("   MHz    rel dB")
    for r in rows:
        r.append(round(r[2] - ref[2], 3))
        flag = ""
        if abs(r[3]) > (0.7 if r[0] <= 1000 else 2.0):
            flag = "  <-- outside spec"
        print(f"{r[0]:8.1f} {r[3]:+8.2f}{flag}")
    span = max(r[3] for r in rows) - min(r[3] for r in rows)
    print(f"peak-to-peak flatness: {span:.2f} dB")

    with open(a.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["freq_mhz", "meter_dbm", "tg_dbm", "rel_db", f"level_set_{a.level:g}dBm"])
        w.writerows([r + [""] for r in rows])
    tagged = f"{os.path.splitext(a.out)[0]}_{a.level:g}dBm_{stamp}.csv"
    with open(tagged, "w", newline="") as fh:
        csv.writer(fh).writerows([["freq_mhz", "meter_dbm", "tg_dbm", "rel_db"]] + rows)
    print(f"\nwrote {a.out} and {tagged}")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.plot([r[0] for r in rows], [r[2] for r in rows], "o-")
        ax.set_xlabel("MHz")
        ax.set_ylabel("TG output, dBm (meter + pad)")
        ax.set_title(f"R3361 TG flatness, set {a.level:g} dBm")
        ax.grid(True)
        png = tagged.replace(".csv", ".png")
        fig.savefig(png, dpi=130)
        print(f"wrote {png}")
    except Exception as exc:
        print("(no plot:", exc, ")")
    if not a.simulate:
        print("restore the analyser span and switch the TG off (TG key) when you are done")


if __name__ == "__main__":
    main()
