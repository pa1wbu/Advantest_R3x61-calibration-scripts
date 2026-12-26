#!/usr/bin/env python3
"""Redraw docs/r3361b_tg_plot.png from the two CSV files in data/ (run from the repository root)."""
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sc = list(csv.DictReader(open("data/R3361B_tgflat_0dBm.csv")))
lv = list(csv.DictReader(open("data/R3361B_tglevels.csv")))
f = [float(r["freq_mhz"]) / 1000 for r in sc]
y = [float(r["tg_dbm"]) for r in sc]
fl = [float(r["freq_mhz"]) / 1000 for r in lv]
ref = float(lv[0]["tg_dbm_at_0"])          # TG level at 30 MHz

fig, (a, b) = plt.subplots(2, 1, figsize=(9, 8), dpi=160, sharex=True, gridspec_kw={"height_ratios": [3, 2]})
a.plot(f, y, color="#1f5fa8", lw=2, label="CW scan, 20 MHz steps (0 dBm setting)")
a.plot(fl, [float(r["tg_dbm_at_0"]) for r in lv], "o", color="#c0392b", label="level test points (0 dBm setting)")
a.axhspan(ref - 2, ref + 2, color="#999", alpha=.15, label=f"±2.0 dB spec band around the 30 MHz value ({ref:.2f} dBm)")
a.axvline(2.6, color="#555", ls="--", lw=1)
a.text(2.58, -12.6, "R3361A limit 2.6 GHz", rotation=90, ha="right", va="bottom", fontsize=8)
a.axvline(2.9, color="#555", ls=":", lw=1)
a.text(2.88, -12.6, "ALC loses control 2.9 GHz", rotation=90, ha="right", va="bottom", fontsize=8)
a.set_ylabel("TG output (dBm), power meter")
a.set_title("R3361B tracking generator output vs frequency", fontsize=11)
a.grid(alpha=.3)
a.legend(fontsize=8, loc="lower left")
for k, c in zip(["step_err_-1", "step_err_-2", "step_err_-3", "step_err_-4"], ["#2c7", "#e90", "#a3a", "#555"]):
    b.plot(fl, [float(r[k]) for r in lv], "o-", color=c, lw=1.2, label=f"setting {k[-2:]} dB vs 0 dBm")
b.axhline(0, color="k", lw=.8)
b.set_ylabel("step error (dB)")
b.set_xlabel("Frequency (GHz)")
b.set_title("Level test: 0 = output follows the setting (ALC in control); >0 = output stuck", fontsize=10)
b.grid(alpha=.3)
b.legend(fontsize=8, loc="upper left")
b.set_xlim(0, 3.65)
plt.tight_layout()
plt.savefig("docs/r3361b_tg_plot.png")
