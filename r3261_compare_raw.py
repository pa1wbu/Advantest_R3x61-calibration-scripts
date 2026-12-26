#!/usr/bin/env python3
"""
Compare two measure_raw.json files (two runs of 'r3261_measure.py measure') point by point.

Use it to see which parts of a correction table are reproducible before writing anything to the
EEPROM.  It prints, for every test frequency,
  * E20 relative to 30 MHz: (analyser - (meter + R)) at the 20 dB setting, minus the same at 30 MHz.
    This is the shape that all six blocks share.
  * D(k,f) - D(k,30): how much the k dB setting differs from the 20 dB setting at f, relative to 30 MHz.
for both runs and their difference.  Differences of a few hundredths of a dB mean the run repeats;
differences of several tenths mean noise, drift or a connection problem.

  python r3261_compare_raw.py RUN1.json RUN2.json [--tracking tracking.json]
"""
import argparse
import json


def load(path):
    raw = json.load(open(path))
    PA = {int(k): v for k, v in raw["PA"].items()}
    I20 = {int(k): v for k, v in raw["I20"].items()}
    D = {tuple(int(x) for x in k.split(",")): v for k, v in raw["D"].items()}
    return raw.get("meta", {}), PA, I20, D


def shapes(PA, I20, D, R, ref=30):
    E20 = {f: I20[f] - (PA[f] + R[f]) for f in PA}
    e20 = {f: E20[f] - E20[ref] for f in PA}
    dd = {(k, f): v - D[(k, ref)] for (k, f), v in D.items()}
    return e20, dd


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run1")
    p.add_argument("run2")
    p.add_argument("--tracking", default="tracking.json")
    a = p.parse_args()
    m1, PA1, I1, D1 = load(a.run1)
    m2, PA2, I2, D2 = load(a.run2)
    R = {int(k): v for k, v in json.load(open(a.tracking)).items()}
    for name, m in (("run 1", m1), ("run 2", m2)):
        if m:
            print(f"{name}: {m.get('model', '?')} serial {m.get('serial', '?')}, {m.get('date', '?')}")
    freqs = sorted(set(PA1) & set(PA2))
    e1, d1 = shapes(PA1, I1, D1, R)
    e2, d2 = shapes(PA2, I2, D2, R)

    print("\nE20 relative to 30 MHz (dB)")
    print("   MHz    run1    run2    diff")
    worst = 0.0
    for f in freqs:
        d = e2[f] - e1[f]
        worst = max(worst, abs(d))
        print(f"{f:6d} {e1[f]:+7.3f} {e2[f]:+7.3f} {d:+7.3f}")
    print(f"   largest difference: {worst:.3f} dB")

    atts = sorted({k for k, _ in D1} & {k for k, _ in D2})
    for k in atts:
        print(f"\nD({k} dB setting) - D at 30 MHz (dB)")
        print("   MHz    run1    run2    diff")
        worst = 0.0
        for f in freqs:
            if (k, f) not in d1 or (k, f) not in d2:
                continue
            d = d2[(k, f)] - d1[(k, f)]
            worst = max(worst, abs(d))
            print(f"{f:6d} {d1[(k, f)]:+7.3f} {d2[(k, f)]:+7.3f} {d:+7.3f}")
        print(f"   largest difference: {worst:.3f} dB")


if __name__ == "__main__":
    main()
