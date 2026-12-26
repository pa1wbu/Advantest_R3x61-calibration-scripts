#!/usr/bin/env python3
"""
Measurement script for the R3261/R3361 2700-3600 MHz frequency-response correction.

Setup: generator -> precision 10 dB pad -> common port of a 2-way splitter; arm A -> HP E4418 + 8481A,
arm B -> analyser (the pad is the same for both arms). HP 8642A supplies 30 MHz, HP 8671B supplies 2000-3600 MHz.

Commands
  selftest   print instrument identities / basic responses (run this first)
  track      measure splitter ratio R(f) = P(arm B) - P(arm A)   -> tracking.json
  measure    measure analyser errors, write corrections.csv      -> r3261_eeprom_tool.py patch
  --simulate runs either command against a software model (no hardware)

Method (see README.md): errors are relative to 30 MHz at the same attenuator setting.
  e20(f) = (I20(f) - Ptrue(f)) - (I20(30) - Ptrue(30)),  Ptrue = P_A + R
  ek(f)  = e20(f) + (d_k(f) - d_k(30)),   d_k(x) = I_k(x) - I_20(x) at equal generator level
  Checks at 2000 and 2600 MHz (factory-corrected) give a per-block chain offset that is
  subtracted (disable with --no-anchor).
  corrections.csv columns: att_db,freq_mhz,e_db   (new EEPROM value = old - round(1000*e))

GPIB codes used (from the manuals; verify with 'selftest' before trusting):
  3261 : CF<f>MZ SP<f>MZ RB<f>KZ AT<n>DB RL<x>DB SI SR PS ML?   (operating manual table 7-2)
  8642A: FR<f>MZ AP<x>DM R1/R0                                    (operating manual table 3-8)
  8671B: Q<7 digits 1GHz..1kHz>Z1  K<range> L<vernier> O1/O0     (operating manual table 3-4)
  E4418: SCPI  UNIT1:POW DBM, SENS1:FREQ, READ?
"""
import argparse
import csv
import json
import math
import random
import re
import statistics
import os
import shutil
import sys
import time

REF_MHZ = 30
CHECK = [2000, 2600]
HIGH = list(range(2700, 3700, 100))
ALL_HI = CHECK + HIGH
ATTS = [0, 10, 20, 30, 40, 50]
BASE_ATT = 20
PLAN = [("MG3700A", [REF_MHZ]), ("8671", ALL_HI)]
LEVEL_HI, LEVEL_LO = -10, -30      # analyser input targets (dBm)

META = {"model": "unknown", "serial": "unknown", "tag": "unknown"}
QUIET = False


class Tee:
    """Copy everything that is printed to a log file, with a time stamp on every line."""
    def __init__(self, path):
        self.console = sys.stdout
        self.f = open(path, "a", buffering=1, encoding="utf-8")
        self.at_line_start = True

    def _log(self, text):
        for part in text.splitlines(True):
            if self.at_line_start:
                self.f.write(time.strftime("%H:%M:%S "))
            self.f.write(part)
            self.at_line_start = part.endswith("\n")

    def write(self, text):
        self.console.write(text)
        self._log(text)
        return len(text)

    def file_only(self, text):
        self._log(text)

    def flush(self):
        self.console.flush()
        self.f.flush()


def vprint(msg):
    """Detail line: always in the log file, on screen unless --quiet."""
    if QUIET and isinstance(sys.stdout, Tee):
        sys.stdout.file_only(msg + "\n")
    else:
        print(msg)


def clean(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "", text.strip()) or "unknown"


def ask_unit(a):
    if a.simulate:
        return clean(a.model or "SIM"), clean(a.serial or "0")
    model = a.model or input("Analyser model under test (e.g. R3261A, R3361B): ")
    serial = a.serial or input("Analyser serial number: ")
    return clean(model), clean(serial)


def tagged(name):
    base, ext = os.path.splitext(name)
    return f"{base}_{META['tag']}_{META['stamp']}{ext}"


def start_log(a, model, serial):
    global QUIET
    stamp = time.strftime('%Y%m%d-%H%M%S')
    META.update(model=model, serial=serial, tag=f"{model}_{serial}", stamp=stamp)
    QUIET = a.quiet
    path = f"{a.cmd}_{model}_{serial}_{stamp}.log"
    sys.stdout = sys.stderr = Tee(path)
    print(f"# log file : {path}")
    print(f"# date     : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"# unit     : analyser {model}, serial {serial}")
    print(f"# command  : {' '.join(sys.argv)}")
    print(f"# python   : {sys.version.split()[0]}")
    return path


# ----------------------------------------------------------------------------- real bench
class Real:
    def __init__(self, a):
        import pyvisa
        rm = pyvisa.ResourceManager()
        op = lambda addr, **k: rm.open_resource(f"GPIB0::{addr}::INSTR", **k)
        self.an = op(a.an, read_termination="\r")
        gens = {g for g, _ in PLAN}
        self.g42 = op(a.g8642) if "8642" in gens else None
        self.mg = op(a.mg3700) if "MG3700A" in gens else None
        self.g71 = op(a.g8671)
        self.pm = op(a.pm)
        self.loss = a.loss
        self.sweep_wait = a.sweep_wait
        self.avg = a.avg
        self.settle = a.settle
        self.span = getattr(a, "span", 10.0)       # analyser span, MHz
        self.peaks = getattr(a, "peaks", 3)        # peak searches per sweep (highest is kept)
        self.pm.timeout = 30000          # E4418 averaging can take several seconds
        for inst in (self.an, self.g42, self.mg, self.g71):
            if inst is not None:
                inst.timeout = 10000
        if self.mg is not None:
            self._mg_setup()
        self._cal_off()
        self.pm.write("*CLS")
        self.pm.write("INIT:CONT OFF")   # READ? needs single-shot mode, else "-213 Init ignored"
        self.pm.write("TRIG:SOUR IMM")
        self.pm.write("UNIT1:POW DBM")
        self.pm.write("SENS1:AVER:COUN 16")

    def _cal_off(self):
        """The internal 30 MHz calibration signal (CLN/CLF/CL?, operating manual p. 7-16) switches the
        analyser input away from the front panel. If it is left on, every reading is meaningless."""
        try:
            resp = self.an.query("CL?").strip()
        except Exception as exc:
            print(f"   WARNING: could not query the calibration signal state (CL?): {exc}")
            return
        on = re.findall(r"\d", resp)[-1:] == ["1"]
        vprint(f"   analyser calibration signal (CL?) -> {resp!r}")
        if on:
            print("   NOTE: the analyser's internal calibration signal was ON; switching it off (CLF)")
            self.an.write("CLF")
            time.sleep(0.5)
            resp = self.an.query("CL?").strip()
            if re.findall(r"\d", resp)[-1:] == ["1"]:
                sys.exit("the analyser's calibration signal will not switch off (CL? still 1); "
                         "switch it off at the front panel and start again")
            print("   calibration signal is now off")

    # sources ---------------------------------------------------------------
    def _mg_setup(self):
        """Anritsu MG3700A: unmodulated CW (commands from the MG3700A operation manual, section 4)."""
        idn = self.mg.query("*IDN?").strip()
        print(f"MG3700A  : {idn}")
        if "MG3700A" not in idn:
            print("   WARNING: the instrument at the MG3700A GPIB address does not identify as an MG3700A")
        for cmd in ("OLU DBM", "DMOD OFF", "PMO OFF", "IQOUT OFF"):
            self.mg.write(cmd)
        vprint("   MG3700A set to unmodulated CW (DMOD OFF, PMO OFF, IQOUT OFF), level unit dBm")

    def source(self, gen, f_mhz, target_dbm):
        dbm = target_dbm + self.loss
        vprint(f"   source {gen}: {f_mhz:g} MHz, {target_dbm:+.1f} dBm wanted at the analyser "
               f"-> generator {dbm:+.1f} dBm (loss {self.loss:g} dB)")
        if gen == "8642":
            self.g42.write(f"FR{f_mhz:g}MZ")
            self.g42.write(f"AP{dbm:.1f}DM")
            self.g42.write("R1")
            vprint(f"   8642A: FR{f_mhz:g}MZ AP{dbm:.1f}DM R1; settling {self.settle:g} s")
            time.sleep(self.settle)
            return
        if gen == "MG3700A":
            self.mg.write(f"FREQ {f_mhz:g}MHZ")
            self.mg.write(f"OLVL {dbm:.2f}DBM")
            self.mg.write("LVL ON")
            vprint(f"   MG3700A: FREQ {f_mhz:g}MHZ OLVL {dbm:.2f}DBM LVL ON; settling {self.settle:g} s")
            time.sleep(self.settle)
            return
        x = round(dbm)
        if not -120 <= x <= 3:
            raise ValueError(f"8671B level {x} dBm out of range")
        r = max(-110, 10 * math.ceil((x - 3) / 10))
        v = x - r
        digits = f"{round(f_mhz * 1000):07d}"
        rc, vc = chr(ord("0") + (-r) // 10), chr(ord("0") + (3 - v))
        code = f"Q{digits}Z1K{rc}L{vc}O1"
        self.g71.write(code)
        vprint(f"   8671B: {code} (level rounded to {x} dBm: range {r} dBm, vernier {v} dB)")
        locked = False
        for n in range(100):                     # wait for phase lock (status bit value 8)
            if not self.g71.read_stb() & 8:
                locked = True
                break
            time.sleep(0.1)
        if locked:
            vprint(f"   8671B phase locked after {n * 0.1:.1f} s; settling {self.settle:g} s")
        else:
            print("   WARNING: 8671B did not report phase lock within 10 s")
        time.sleep(self.settle)

    def sources_off(self):
        if self.g42 is not None:
            self.g42.write("R0")
        if self.mg is not None:
            self.mg.write("LVL OFF")                 # RF output off (manual section 4.6.8)
            time.sleep(0.3)
            try:
                state = self.mg.query("LVL?").strip()
            except Exception as e:                   # query failing must not stop the shutdown
                state = f"no answer ({e})"
            print(f"   MG3700A RF output switched off (LVL? -> {state})")
        if self.g71 is not None:
            self.g71.write("O0")
            print("   8671B RF output switched off")

    # power meter -----------------------------------------------------------
    def meter(self, f_mhz):
        self.pm.write(f"SENS1:FREQ {f_mhz}MHZ")
        vprint(f"   meter: cal-factor frequency set to {f_mhz} MHz, reading (16 averages)")
        time.sleep(1.0)
        try:
            val = float(self.pm.query("READ?"))
        except Exception:
            print("meter error queue:", self.pm.query("SYST:ERR?").strip())
            raise
        vprint(f"   meter reads {val:.3f} dBm")
        return val

    # analyser --------------------------------------------------------------
    def analyser(self, f_mhz, att, ref_dbm):
        a = self.an
        vprint(f"   analyser: CF {f_mhz} MHz, span {self.span:g} MHz, RBW 100 kHz, "
               f"input attenuator {att} dB, reference level {ref_dbm:g} dBm")
        a.write(f"CF{f_mhz}MZ")
        a.write(f"SP{self.span:g}MZ")
        a.write("RB100KZ")
        a.write(f"AT{att}DB")
        a.write(f"RL{ref_dbm}DB")
        vals = []
        for i in range(1, self.avg + 1):
            a.write("SI")
            a.write("SR")
            time.sleep(self.sweep_wait)
            # A peak search that lands off the peak can only read LOW, so keep the highest of
            # several searches on the same sweep (the marker sometimes needs more than one PS).
            best, best_f, levels, freqs = None, None, [], []
            for _ in range(self.peaks):
                a.write("PS")
                resp = a.query("ML?")
                nums = re.findall(r"[-+]?\d+\.?\d*(?:E[-+]?\d+)?", resp)
                if not nums:
                    raise RuntimeError(f"cannot parse marker level: {resp!r}")
                v = float(nums[-1])
                levels.append(v)
                fmk = self._marker_mhz()
                if fmk is not None:
                    freqs.append(fmk)
                if best is None or v > best:
                    best, best_f = v, fmk
            vals.append(best)
            lv = ", ".join(f"{x:.2f}" for x in levels)
            mk = f", marker {best_f:.3f} MHz" if best_f is not None else ""
            vprint(f"     sweep {i}/{self.avg}: {best:.2f} dBm (peak searches: {lv}{mk})")
            if len(freqs) > 1 and max(freqs) - min(freqs) > 0.05:
                print(f"   note: peak searches at {f_mhz} MHz landed on different frequencies: "
                      f"{[round(x, 3) for x in freqs]} MHz (marker not stable on the peak)")
            if best_f is not None:
                self.last_mf = best_f
        mean = sum(vals) / len(vals)
        spread = max(vals) - min(vals)
        vprint(f"   analyser mean {mean:.3f} dBm over {len(vals)} sweeps (spread {spread:.2f} dB)")
        if spread > 0.2:
            print(f"   note: analyser readings at {f_mhz} MHz, {att} dB attenuation setting: "
                  f"spread {spread:.2f} dB: {[round(x, 2) for x in vals]}")
        return mean

    def _marker_mhz(self):
        """Marker frequency in MHz via MF? (operating manual Table 7-2, example 7-7); None if unavailable."""
        if not getattr(self, "mf_ok", True):
            return None
        try:
            resp = self.an.query("MF?")
            nums = re.findall(r"[-+]?\d+\.?\d*(?:E[-+]?\d+)?", resp)
            return float(nums[-1]) / 1e6
        except Exception as exc:        # do not let a read-back problem stop the measurement
            print(f"   note: MF? failed ({exc}); marker frequency read-back disabled")
            self.mf_ok = False
            return None

    def pause(self, msg):
        input(f"\n>> {msg}\n   Press Enter when done... ")

    def selftest(self):
        print("meter    :", self.pm.query("*IDN?").strip())
        print("analyser : CF? ->", self.an.query("CF?").strip())
        print(f"settings : loss {self.loss:g} dB, settle {self.settle:g} s, sweep wait {self.sweep_wait:g} s, "
              f"avg {self.avg}, span {self.span:g} MHz, peak searches {self.peaks}")
        self.sources_off()          # harmless RF-off; makes the generators go to REMOTE
        self.pause("Check the generators are addressed correctly (front panels show REMOTE)")


# ----------------------------------------------------------------------------- simulator
class Sim:
    """Hidden model: indicated = true + g(f) + s_k(f) + c (c = constant absolute offset)."""
    def __init__(self, a):
        self.pos = "A"
        self.out = {}
        self.loss = a.loss
        self.noise = a.sim_noise
        self.rng = random.Random(1)

    @staticmethod
    def g(f):        # response error vs 30 MHz; factory-corrected below 2.6 GHz
        return 0.0 if f <= 2600 else -0.25 * (f - 2600) / 100 + 0.1 * math.sin(f / 150)

    @staticmethod
    def s(k, f):     # attenuator step error relative to the 20 dB setting
        return 0.01 * ((k - BASE_ATT) / 10) * (f / 1000 + 0.03)

    @staticmethod
    def R(f):        # splitter ratio, arm B minus arm A
        return -0.12 - 0.03 * f / 1000

    def source(self, gen, f, target):
        self.out = {"f": f, "target": target}

    def sources_off(self):
        pass

    def meter(self, f):
        t = self.out["target"] - self.R(f) if self.pos == "A" else self.out["target"]
        return t + 0.0 + self.rng.gauss(0, self.noise)

    def analyser(self, f, att, ref):
        return self.out["target"] + self.g(f) + self.s(att, f) + 0.07 + self.rng.gauss(0, self.noise)

    def pause(self, msg):
        print(f"[sim] {msg}")
        if "arm B" in msg:
            self.pos = "B"
        if "arm A" in msg:
            self.pos = "A"

    def selftest(self):
        print("simulation: nothing to test")


# ----------------------------------------------------------------------------- procedures
def track(b, a):
    only = {int(x) for x in a.only.split(",")} if a.only else None
    plan = [(g, [f for f in fl if only is None or f in only]) for g, fl in PLAN]
    plan = [(g, fl) for g, fl in plan if fl]
    if only and not plan:
        sys.exit(f"--only {a.only}: none of these frequencies is in the plan")
    old = {}
    if (only or a.merge == "average") and os.path.exists("tracking.json"):
        old = {int(k): v for k, v in json.load(open("tracking.json")).items()}
    P = {}
    total = sum(len(fl) for _, fl in plan) * 2
    n = 0
    print(f"track: {total} meter readings, {a.track_level:+.1f} dBm wanted at the sensor/analyser plane")
    for gen, fl in plan:
        b.pause(f"Connect the {gen} generator to the splitter input")
        for arm in ("A", "B"):
            b.pause(f"Connect the power sensor to arm {arm}"
                    + (" (at the point where the analyser will connect; the pad stays on the splitter common port)" if arm == "B" else ""))
            for f in fl:
                n += 1
                print(f"[{n}/{total}] {gen} {f} MHz, sensor on arm {arm}")
                b.source(gen, f, a.track_level)
                P[(arm, f)] = b.meter(f)
                print(f"  {gen} {f:5d} MHz arm {arm}: {P[(arm, f)]:8.3f} dBm")
    new = {f: P[("B", f)] - P[("A", f)] for _, fl in plan for f in fl}
    hist = {}                                  # every track result ever taken, per frequency
    if os.path.exists("tracking_history.json"):
        hist = {int(k): list(v) for k, v in json.load(open("tracking_history.json")).items()}
    for f, v in new.items():
        hist.setdefault(f, []).append(v)
    json.dump({str(f): hist[f] for f in sorted(hist)}, open("tracking_history.json", "w"), indent=1)
    R = dict(old)
    print("splitter ratio R(f) = arm B - arm A:")
    flagged = []
    for f, v in new.items():
        extra = ""
        if f in old:
            extra = f"   (previous {old[f]:+.3f}, difference {v - old[f]:+.3f} dB)"
        if a.merge == "average" and f in old:
            v = (v + old[f]) / 2
            extra += f" -> average {v:+.3f}"
        elif a.merge == "median":
            h = hist[f]
            v = statistics.median(h)
            spread = max(h) - min(h)
            mad = statistics.median(abs(x - v) for x in h)      # robust scatter: one bad run does not count
            extra = f"   ({len(h)} runs, spread {spread:.2f} dB, scatter {mad:.2f} dB) -> median {v:+.3f}"
            if len(h) >= 3 and mad > 0.2:
                flagged.append(f)
                extra += "   <-- scatter > 0.2 dB"
        R[f] = v
        print(f"  {f:>5d} MHz: {new[f]:+.3f} dB{extra}")
    if flagged:
        print("frequencies with a robust scatter above 0.2 dB (reconnect and measure again): "
              + ",".join(str(f) for f in flagged))
        print(f"  e.g.  track --grid full --only {','.join(str(f) for f in flagged)} --merge median ...")
    json.dump({str(f): R[f] for f in sorted(R)}, open("tracking.json", "w"), indent=1)
    shutil.copyfile("tracking.json", tagged("tracking.json"))
    shutil.copyfile("tracking_history.json", tagged("tracking_history.json"))
    print(f"wrote tracking.json, tracking_history.json and {tagged('tracking.json')}")


def smooth_r(R, n):
    """Moving mean of the splitter ratio over n neighbouring grid points (n odd; the window shrinks
    symmetrically at both ends, so the 30 MHz anchor is never mixed with its neighbours)."""
    if n <= 1:
        return dict(R)
    fs = sorted(R)
    r = (n - 1) // 2
    out = {}
    for i, f in enumerate(fs):
        k = min(r, i, len(fs) - 1 - i)
        out[f] = sum(R[g] for g in fs[i - k:i + k + 1]) / (2 * k + 1)
    print(f"splitter ratio smoothed with a {n}-point moving mean (raw -> smoothed):")
    for f in fs:
        print(f"  {f:5d} MHz: {R[f]:+.3f} -> {out[f]:+.3f}")
    return out


def measure(b, a):
    R = smooth_r({int(k): v for k, v in json.load(open("tracking.json")).items()}, a.smooth_r)
    PA, I20, D = {}, {}, {}
    total = sum(len(fl) for _, fl in PLAN)
    n, t0 = 0, time.time()
    print(f"measure: {total} frequencies x {len(ATTS)} attenuator settings "
          f"({a.avg} sweeps per reading, {a.peaks} peak searches per sweep)")
    for gen, fl in PLAN:
        b.pause(f"Connect the {gen} generator to the splitter input, the power sensor to arm A "
                f"and the analyser (RF input) to arm B")
        for f in fl:
            n += 1
            el = time.time() - t0
            eta = f", elapsed {el / 60:.1f} min" + (
                f", about {el / (n - 1) * (total - n + 1) / 60:.0f} min to go" if n > 1 else "")
            print(f"\n=== [{n}/{total}] {gen} {f} MHz{eta}")
            print(f"  -- reference reading with the {BASE_ATT} dB attenuator setting")
            b.source(gen, f, LEVEL_HI)
            PA[f] = b.meter(f)
            I20[f] = b.analyser(f, BASE_ATT, LEVEL_HI)
            print(f"  meter (arm A) {PA[f]:.3f} dBm, analyser {I20[f]:.3f} dBm at {BASE_ATT} dB, "
                  f"splitter ratio {R[f]:+.3f} dB")
            dev = I20[f] - (PA[f] + R[f])
            if abs(dev) > 3.0 and not a.no_check:
                print(f"\n  *** SANITY CHECK FAILED: the analyser reads {dev:+.1f} dB away from the power meter at "
                      f"{f} MHz (normal: within about 1.5 dB).")
                print("  *** Probably the analyser is not connected to arm B (loose or open connection), the wrong "
                      "input is used, or a cable/barrel has come loose.")
                ans = input("  Continue anyway? [y/N] ").strip().lower()
                if ans != "y":
                    b.sources_off()
                    sys.exit("measure aborted: check the connections and start again (use --no-check to skip this test)")
            for k in ATTS:
                if k == BASE_ATT:
                    continue
                tgt = LEVEL_LO if k < BASE_ATT else LEVEL_HI
                print(f"  -- attenuator step test: {k} dB vs {BASE_ATT} dB setting, {tgt:+.0f} dBm at the analyser")
                b.source(gen, f, tgt)
                x = b.analyser(f, k, tgt)
                y = b.analyser(f, BASE_ATT, tgt)
                D[(k, f)] = x - y
                print(f"  {k} dB setting {x:.3f} dBm, {BASE_ATT} dB setting {y:.3f} dBm -> D = {x - y:+.3f} dB")
            print(f"  {gen} {f:5d} MHz done")
    b.sources_off()
    raw = {"meta": {"model": META["model"], "serial": META["serial"], "date": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "args": sys.argv[1:]},
           "PA": {str(f): v for f, v in PA.items()},
           "I20": {str(f): v for f, v in I20.items()},
           "R_used": {str(f): v for f, v in R.items()},
           "D": {f"{k},{f}": v for (k, f), v in D.items()}}
    json.dump(raw, open("measure_raw.json", "w"), indent=1)
    shutil.copyfile("measure_raw.json", tagged("measure_raw.json"))
    print(f"wrote measure_raw.json and {tagged('measure_raw.json')} "
          "(raw readings; 'recompute' can rebuild corrections.csv from them)")
    return finalize(PA, I20, D, R, a)


def recompute(a):
    raw = json.load(open(a.raw))
    PA = {int(f): v for f, v in raw["PA"].items()}
    I20 = {int(f): v for f, v in raw["I20"].items()}
    D = {tuple(int(x) for x in key.split(",")): v for key, v in raw["D"].items()}
    R = smooth_r({int(k): v for k, v in json.load(open(a.tracking)).items()}, a.smooth_r)
    if a.zero_r:
        R = {f: 0.0 for f in R}
        print("splitter ratio R(f) set to 0 for all frequencies")
    return finalize(PA, I20, D, R, a)


def finalize(PA, I20, D, R, a):
    meas = sorted(f for f in PA if f != REF_MHZ)
    full = bool(meas) and meas[0] < 1000            # whole-grid run (100..3600 MHz), anchored on 30 MHz
    E20 = {f: I20[f] - (PA[f] + R[f]) for f in PA}
    e = {}
    for k in ATTS:
        for f in meas:
            e20 = E20[f] - E20[REF_MHZ]
            e[(k, f)] = e20 if k == BASE_ATT else e20 + D[(k, f)] - D[(k, REF_MHZ)]
    print(f"\nerror at {REF_MHZ} MHz is the reference; E20(f) = analyser - (meter + R) per frequency:")
    for f in sorted(E20):
        print(f"  {f:5d} MHz: {E20[f]:+.3f} dB")
    out_f = meas if full else HIGH
    rows = []
    if full:
        print("whole-grid run: all corrections are relative to the 30 MHz internal-calibration level (no anchor)")
    for k in ATTS:
        if full or a.no_anchor or a.anchor == "none":
            off = 0.0
        else:
            print(f"block {k:2d} dB: check offsets 2000/2600 = "
                  f"{e[(k, 2000)]:+.3f} / {e[(k, 2600)]:+.3f} dB")
            if a.anchor == "2600":
                off = e[(k, 2600)]
            elif a.anchor == "2000":
                off = e[(k, 2000)]
            else:
                off = statistics.mean(e[(k, c)] for c in CHECK)
            vprint(f"   chain offset subtracted for the {k} dB block: {off:+.3f} dB")
            if abs(off) > 0.2:
                print("   WARNING: large chain offset - check splitter tracking / cal factors")
        for f in out_f:
            rows.append((k, f, round(e[(k, f)] - off, 3)))
    if full:                                       # grid points inside a gap of the plan: linear interpolation
        have = {(k, f): v for k, f, v in rows}
        gap = [g for g in range(meas[0], meas[-1] + 1, 100) if g not in meas]
        for k in ATTS:
            for g in gap:
                lo = max(f for f in meas if f < g)
                hi = min(f for f in meas if f > g)
                v = have[(k, lo)] + (have[(k, hi)] - have[(k, lo)]) * (g - lo) / (hi - lo)
                rows.append((k, g, round(v, 3)))
        if gap:
            print(f"grid points {gap[0]}-{gap[-1]} MHz were not measured (generator gap): "
                  f"filled by linear interpolation between {max(f for f in meas if f < gap[0])} and "
                  f"{min(f for f in meas if f > gap[-1])} MHz")
        rows.sort()
    with open("corrections.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["att_db", "freq_mhz", "e_db"])
        w.writerows(rows)
    shutil.copyfile("corrections.csv", tagged("corrections.csv"))
    ed = {(k, f): v for k, f, v in rows}
    freqs_out = sorted({f for _, f, _ in rows})
    print("\ncorrections e_db (indicated - true; new EEPROM value = old - 1000*e):")
    print("  att dB " + " ".join(f"{f:6d}" for f in freqs_out))
    for k in ATTS:
        print(f"  {k:6d} " + " ".join(f"{ed[(k, f)]:+6.2f}" for f in freqs_out))
    print(f"wrote corrections.csv and {tagged('corrections.csv')} "
          f"({len(rows)} rows, anchor = {'30 MHz' if full else ('none' if a.no_anchor else a.anchor)})")
    return e


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["selftest", "track", "measure", "recompute"])
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--an", type=int, default=27, help="analyser GPIB address")
    p.add_argument("--g8642", type=int, default=1)
    p.add_argument("--mg3700", type=int, default=23, help="Anritsu MG3700A GPIB address")
    p.add_argument("--lo-gen", choices=["mg3700a", "8642a"], default="mg3700a",
                   help="generator for the low frequencies (30 MHz and, with --grid full, up to --split)")
    p.add_argument("--split", type=int, default=2000,
                   help="--grid full with the MG3700A: first frequency measured with the 8671B, MHz")
    p.add_argument("--g8671", type=int, default=26)
    p.add_argument("--pm", type=int, default=18)
    p.add_argument("--loss", type=float, default=14.0, help="estimated generator-to-analyser loss, dB")
    p.add_argument("--track-level", type=float, default=-20.0, help="generator level for tracking, dBm")
    p.add_argument("--level-hi", type=float, default=-20.0, help="analyser input level for the 20 dB-setting measurement, dBm")
    p.add_argument("--level-lo", type=float, default=-30.0, help="analyser input level for the attenuator step tests below 20 dB, dBm")
    p.add_argument("--sweep-wait", type=float, default=3.0)
    p.add_argument("--avg", type=int, default=5, help="analyser sweeps averaged per reading")
    p.add_argument("--settle", type=float, default=3.0, help="seconds to wait after each generator change")
    p.add_argument("--span", type=float, default=10.0, help="analyser span, MHz")
    p.add_argument("--peaks", type=int, default=3, help="peak searches per sweep; the highest reading is kept")
    p.add_argument("--grid", choices=["high", "full"], default="high",
                   help="high: 2000/2600 checks + 2700-3600 MHz (default); full: 100-3600 MHz anchored on 30 MHz "
                        "(MG3700A up to --split, 8671B above; with --lo-gen 8642a: 100-1000 and 1600-3600 MHz, "
                        "1100-1500 MHz interpolated)")
    p.add_argument("--only", help="track: re-measure only these frequencies (comma list, MHz) and update "
                                  "them in the existing tracking.json")
    p.add_argument("--merge", choices=["replace", "average", "median"], default="replace",
                   help="track: replace the values, average old and new, or take the median of all runs kept in "
                        "tracking_history.json (best against a single bad connection; flags spreads above 0.3 dB)")
    p.add_argument("--smooth-r", type=int, default=1, metavar="N",
                   help="measure/recompute: smooth the splitter ratio R(f) with an N-point moving mean "
                        "(odd N, e.g. 5). Only sensible for a resistive splitter, whose real tracking is smooth; "
                        "it averages down the run-to-run connection scatter. 1 = off (default)")
    p.add_argument("--no-check", action="store_true",
                   help="measure: do not stop when the analyser and the meter differ by more than 3 dB")
    p.add_argument("--no-anchor", action="store_true")
    p.add_argument("--anchor", choices=["mean", "2600", "2000", "none"], default="mean",
                   help="reference for the chain offset: mean of the 2000 and 2600 MHz checks, or one of them")
    p.add_argument("--raw", default="measure_raw.json", help="recompute: raw readings file")
    p.add_argument("--tracking", default="tracking.json", help="recompute: splitter ratio file")
    p.add_argument("--zero-r", action="store_true", help="recompute: ignore the splitter ratio R(f)")
    p.add_argument("--sim-noise", type=float, default=0.01)
    p.add_argument("--model", help="analyser model under test, e.g. R3261A (prompted if omitted)")
    p.add_argument("--serial", help="analyser serial number (prompted if omitted)")
    p.add_argument("--quiet", action="store_true", help="show less on screen (the log file still gets every detail)")
    a = p.parse_args()
    global LEVEL_HI, LEVEL_LO
    LEVEL_HI, LEVEL_LO = a.level_hi, a.level_lo
    global PLAN
    lo = "MG3700A" if a.lo_gen == "mg3700a" else "8642"
    if a.grid == "full" and lo == "MG3700A":
        PLAN = [(lo, [REF_MHZ] + list(range(100, a.split, 100))), ("8671", list(range(a.split, 3700, 100)))]
    elif a.grid == "full":
        PLAN = [(lo, [REF_MHZ] + list(range(100, 1100, 100))), ("8671", list(range(1600, 3700, 100)))]
    else:
        PLAN = [(lo, [REF_MHZ]), ("8671", ALL_HI)]
    model, serial = ask_unit(a)
    start_log(a, model, serial)
    if a.cmd == "recompute":
        recompute(a)
        return
    b = Sim(a) if a.simulate else Real(a)
    {"selftest": lambda: b.selftest(), "track": lambda: track(b, a), "measure": lambda: measure(b, a)}[a.cmd]()


if __name__ == "__main__":
    main()
