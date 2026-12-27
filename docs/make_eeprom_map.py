#!/usr/bin/env python3
"""Draw docs/r3261_eeprom_map.png, the map of the R3261/R3361 correction EEPROM (run from the repository root)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon

C = dict(grid="#8fb4d9", blk="#f2b36d", csum="#c0392b", marker="#6aa84f", unk="#999999", free="#eeeeee",
         add="#e8873a", fac="#f7d9b5", ink="#222222")
fig, ax = plt.subplots(figsize=(13, 11.8), dpi=170)
ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")

def box(x, y, w, h, color, text="", fs=8, ec="#444", lw=0.8, tc=C["ink"], bold=False):
    ax.add_patch(Rectangle((x, y), w, h, fc=color, ec=ec, lw=lw))
    if text:
        ax.text(x + w/2, y + h/2, text, ha="center", va="center", fontsize=fs, color=tc,
                fontweight="bold" if bold else "normal", linespacing=1.15)

def funnel(x0, w0, y0, x1, w1, y1):
    ax.add_patch(Polygon([(x0, y0), (x0 + w0, y0), (x1 + w1, y1), (x1, y1)], fc="#00000010", ec="#777", lw=0.6, ls="--"))

ax.text(50, 98, "Advantest R3261 / R3361 correction EEPROM: what has been identified so far", ha="center", fontsize=13, fontweight="bold")
ax.text(50, 95.3, "16 KB image, CPU address 0x1A0000-0x1A3FFF, big-endian 16-bit words. Offsets below are within the image.", ha="center", fontsize=8.5, color="#555")

# ---- level 1: whole image (0x0000-0x3FFF)
X0, W = 4, 92
def xo(off): return X0 + W * off / 0x4000
y1, h = 82, 6
ax.text(X0, y1 + h + 1.2, "1. Whole image (0x0000-0x3FFF): over 90 % unused (0xFF fill)", fontsize=9.5, fontweight="bold", ha="left")
box(X0, y1, W, h, C["free"], "")
ax.text(xo(0x1800), y1 + h/2, "unused (0xFF)", ha="center", va="center", fontsize=9, color="#777")
box(xo(0), y1, max(xo(0x522) - xo(0), 0.9), h, "#c9e4bf", "")
box(xo(0x3FD0), y1, W * 0x30 / 0x4000 + 0.5, h, "#f5a742", "")
for off, lab, ha in [(0, "0x0000", "left"), (0x522, "0x0522", "left")]:
    ax.text(xo(off), y1 - 1.3, lab, fontsize=7, ha=ha, color="#555")
ax.text(X0 + W, y1 - 1.3, "0x3FD0-0x3FFF", fontsize=7, ha="right", color="#555")
ax.text(xo(0) + 0.2, y1 + h + 0.0, "", fontsize=7)
ax.annotate("grid + 6 correction blocks + checksum\n(1.3 KB, section 2)", xy=(xo(0x290), y1), xytext=(8, 73.0),
            fontsize=8, ha="left", arrowprops=dict(arrowstyle="-", color="#777", lw=0.7))
ax.annotate("marker, model code, option words\n(48 bytes, section 4)", xy=(xo(0x3FE8), y1), xytext=(84, 73.0),
            fontsize=8, ha="center", arrowprops=dict(arrowstyle="-", color="#777", lw=0.7))

# ---- level 2: 0x0000-0x0522
y2 = 55.5; X2, W2 = 4, 92; h2 = 9
def x2(off): return X2 + W2 * off / 0x522
funnel(xo(0), max(xo(0x522) - xo(0), 0.9), y1 - 0.2, X2, W2, y2 + h2 + 0.2)
ax.text(X2, y2 + h2 + 1.5, "2. Offsets 0x0000-0x0521 (all spectrum-analyser level correction)", fontsize=9.5, fontweight="bold", ha="left")
box(x2(0), y2, x2(0x148) - x2(0), h2, C["grid"], "frequency grid\n0x0000-0x0147\n41 x (MHz, 0.1 Hz)", 7.5)
names = [0, 10, 20, 30, 40, 50]
for k in range(6):
    a = 0x148 + 164 * k
    box(x2(a), y2, x2(a + 164) - x2(a), h2, "#c9e4bf", f"block {k}\nSA input\nattenuator {names[k]} dB\n0x{a:04X}", 7.5)
box(x2(0x520), y2, x2(0x522) - x2(0x520) + 0.8, h2, C["csum"], "", ec="#444")
ax.annotate("16-bit checksum\n0x0520 (sum of the\nwords 0x0000-0x051F)", xy=(x2(0x521), y2), xytext=(90, y2 - 6.5), fontsize=7.5, ha="center",
            arrowprops=dict(arrowstyle="-", color=C["csum"], lw=1))
ax.text(X2, y2 - 1.5, "6 blocks, one per spectrum-analyser (SA) input\nattenuator setting; 164 bytes each = 41 signed\n32-bit values; unit 0.001 dB; the value is\nADDED to the displayed level",
        ha="left", va="top", fontsize=7.8, color="#444", zorder=5, linespacing=1.3)

# ---- level 3: one block, 41 entries
y3 = 33; X3, W3 = 4, 92
funnel(x2(0x148 + 164 * 2), x2(0x148 + 164 * 3) - x2(0x148 + 164 * 2), y2 - 0.2, X3, W3, y3 + h + 0.2)
ax.text(X3, y3 + h + 1.5, "3. Inside one block (one SA input attenuator setting): 41 values, one per grid frequency (same grid in all six blocks)", fontsize=9.5, fontweight="bold", ha="left")
labels = ["0", "9k", "20k", "10M", "30M"] + [str(f) for f in range(100, 3700, 100)]
w = W3 / 41
for i in range(41):
    col = C["grid"]
    if i == 4: col = "#6fa66f"           # 30 MHz reference
    elif i < 4: col = "#dcdcdc"
    elif i <= 30: col = "#c9e4bf"
    else: col = "#d9c6ee"
    box(X3 + i * w, y3, w, h, col, "", ec="#555", lw=0.5)
    ax.text(X3 + i * w + w/2, y3 + h/2, labels[i], rotation=90, ha="center", va="center", fontsize=6.5)
ax.text(X3, y3 - 1.6, "entry 0..40 (labels: Hz / kHz / MHz)", fontsize=7, color="#666", ha="left")
# legend row
lg = [("#6fa66f", "30 MHz = reference for all relative measurements"), ("#c9e4bf", "100-2600 MHz: factory data (2600 MHz = A-model limit)"),
      ("#d9c6ee", "2700-3600 MHz: new calibration data. Missing on A-modded-to-B units; measured and written by the scripts")]
for j, (c, t) in enumerate(lg):
    yy = y3 - 4.2 - 2.9 * j
    box(X3, yy, 2.2, 1.9, c, "", ec="#555", lw=0.5)
    ax.text(X3 + 3, yy + 0.95, t, fontsize=7.8, va="center")

# ---- level 4: marker, model code, option words
y4 = 1.4; X4, W4 = 4, 92
ax.text(X4, y4 + 19.0, "4. Offsets 0x3FD0-0x3FFF: format marker, model code and option words (outside the checksum)", fontsize=9.5, fontweight="bold", ha="left")
# kind: m = verified, value on (green); o = verified, shown "off" (sand); q = unverified (orange)
cols = [  # addr, code, function, R3261 image, R3361 image, kind
 ("0x3FD0", "1111", "format\nmarker\n'new format'", "1111", "1111", "m"),
 ("0x3FE0", "0003", "model code\nhigh word\n(don't\nchange)", "0003", "0003", "m"),
 ("0x3FE2", "261B/361B", "model code\nlow word:\n261A/B or\n361A/B", "261B", "361B", "m"),
 ("0x3FE4", "1111", "controller\nboard (1111\nonly if\ninstalled!)", "0000", "0000", "o"),
 ("0x3FE6", "2222", "OBW/ADJ\noption", "2222", "2222", "m"),
 ("0x3FE8", "3333", "gated sweep\noption", "0000", "0000", "o"),
 ("0x3FEA", "4444", "serial I/O\noption", "0000", "0000", "o"),
 ("0x3FEC", "5555", "preselector\noption", "0000", "0000", "o"),
 ("0x3FEE", "6666", "new synth.\n(hardware\nvariant flag,\ndon't\nchange)", "6666", "0000", "q"),
 ("0x3FF0", "7777", "recall speed\nnormal/fast\n(user\nsetting)", "0000", "0000", "o"),
 ("0x3FF2", "8888", "multi\nmarker\noption", "8888", "8888", "m"),
 ("0x3FF4", "9999", "MKR DSP\ndisplay pref.\n(user toggle)", "FFFF", "FFFF", "q"),
 ("0x3FF6", "AAAA", "printer\noption", "0000", "FFFF", "o"),
 ("0x3FF8", "BBBB", "settling\ndelay flag\n(no menu\nsetter)", "FFF7", "FFFF", "q"),
 ("0x3FFA", "CCCC", "power\naveraging\n(also needs\nROM flag)", "FFFF", "FFFF", "o"),
 ("0x3FFC", "DDDD", "CDMA meas.\n(also needs\nROM flag)", "FFFF", "FFFF", "o"),
 ("0x3FFE", "EEEE", "QP detector\n(EMI)", "FFAA", "FFFF", "q"),
]
n = len(cols); cw = W4 / n
rows = [("address", 2.0), ("code", 2.0), ("meaning", 6.4), ("R3261 image", 2.4), ("R3361 image", 2.4)]
yy = y4 + 17.4
for r, (rl, rh) in enumerate(rows):
    yy -= rh
    for c, (ad, code, fn, a, b, kind) in enumerate(cols):
        txt = [ad, code, fn, a, b][r]
        if r < 3:
            fc = {"m": "#e6efe0", "o": "#fdebd0", "q": "#f5a742"}[kind]
        else:
            if kind == "q": fc = "#f5a742"
            elif kind == "m": fc = "#bcd9b0"
            else: fc = "#fdebd0"
        ax.add_patch(Rectangle((X4 + c * cw, yy), cw, rh, fc=fc, ec="#666", lw=0.6))
        ax.text(X4 + c * cw + cw/2, yy + rh/2, txt, ha="center", va="center", fontsize=5.8 if r == 2 else (5.4 if len(txt) > 6 and r == 1 else 6.6),
                fontweight="bold" if r >= 3 else "normal", family="monospace" if r in (0, 1, 3, 4) else None, linespacing=1.15)
    ax.text(X4 - 0.4, yy + rh/2, rl, ha="right", va="center", fontsize=6.0, color="#555")
for xx, c, t in [(X4, "#bcd9b0", "verified (on the unit or in the firmware)"),
                 (X4 + 38, "#f5a742", "unverified"),
                 (X4 + 58, "#fdebd0", "off: 0000, or FFFF = never written")]:
    box(xx, y4 - 0.1, 1.8, 1.0, c, "", ec="#555", lw=0.5)
    ax.text(xx + 2.4, y4 + 0.4, t, fontsize=7.3, va="center")
ax.text(X4, y4 - 1.0, "Meanings from firmware analysis (the boot-banner option list and the code that tests each word), cross-checked with chick0n's EEVblog post 'Hacking the Advantest R3*61\n"
        "Spectrum Analyzers' (Aug 2013). A word enables its option only when it holds exactly its code. Power averaging and CDMA also need a build flag in the ROM, which is 0000 in the\n"
        "firmware image examined. 0x3FF0 (recall speed) and 0x3FF4 are user settings, not hardware options. 0xFFF7 and 0xFFAA are not written by any firmware routine and enable nothing.\n"
        "The preselector is an option word in the firmware; whether the hardware exists in this generation is unverified.",
        fontsize=6.8, ha="left", va="top", color="#444", linespacing=1.35)

fig.text(0.5, 0.012, "No tracking-generator (TG) calibration data in this EEPROM or in the firmware: the TG is leveled by an analogue ALC loop (docs/tg_calibration_findings.md).",
         ha="center", fontsize=9.5, color=C["csum"], fontweight="bold")
plt.savefig("docs/r3261_eeprom_map.png", bbox_inches="tight", pad_inches=0.25)
