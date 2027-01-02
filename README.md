# Advantest R3261 / R3361: attenuator correction data and tracking-generator check

Python tools to measure, repair and verify the frequency-response correction data in the EEPROM of an
Advantest R3261 / R3361 spectrum analyser, plus two scripts that measure the R3361 tracking generator (TG)
with a power meter. Everything talks GPIB through PyVISA, and every script has a `--simulate` mode so you can
try it without hardware.

Written by Wilko, PA1WBU, together with Claude (Anthropic).

> ⚠️ **Work in progress:** the R3361B tracking-generator hardware investigation is not finished. See
> [Tracking generator (R3361B)](#tracking-generator-r3361b) below and the running notes in
> [docs/tg_calibration_findings.md](docs/tg_calibration_findings.md#4-conclusion-and-next-steps).

## Background

The R3261A / R3361A (to 2.6 GHz) can be turned into the B model (to 3.6 GHz) by changing the model code in the
correction EEPROM. The frequency-response correction data above 2600 MHz is then missing: it holds zeros or a
copy of the 2600 MHz value, because the factory never calibrated it for this frequency range. On an R3261B (originally an R3261A, modded to B) the analyser read
1.2 to 2.3 dB too high at 3 GHz.

The EEPROM (16 KB, CPU address 0x1A0000-0x1A3FFF) holds six blocks, one per input attenuator setting
(0, 10 ... 50 dB), of 41 values each, one per grid frequency (0 Hz, 9 kHz, 20 kHz, 10 MHz, 30 MHz, then 100 to
3600 MHz in 100 MHz steps). The unit is 0.001 dB and the value is **added** to the displayed level. A 16-bit
checksum covers the table. The layout was derived from the firmware and the maintenance manual.

![Map of the correction EEPROM](docs/r3261_eeprom_map.png)

*What has been identified so far in the 16 KB image. Green = verified, orange = unverified. The option-word meanings in section 4 are from chick0n's EEVblog post "Hacking the Advantest R3*61 Spectrum Analyzers" (Aug 2013). Redraw with `python docs/make_eeprom_map.py`.*

The method: all errors are measured **relative to 30 MHz at the same attenuator setting**, using an HP E4418 +
8481A power meter as the reference. The 20 dB setting is measured at every frequency; the other attenuator
settings are measured as their difference from 20 dB at equal generator level. Checks at 2000 and 2600 MHz, which
are factory-corrected, give a chain offset that is subtracted.

## Model code and option words

Besides the correction data, the end of the EEPROM holds the model code and a row of option words (offsets 0x3FD0-0x3FFF,
outside the checksum). The firmware tests each word for one exact code; any other value, including `0000` and the `FFFF` of an
unwritten word, means off. The meanings come from analysing the firmware (the boot-banner option list and the code that tests each
word), cross-checked with chick0n's EEVblog post "Hacking the Advantest R3*61 Spectrum Analyzers" (Aug 2013). The scripts never
write to these words.

| Offset | Meaning | Code | R3261 image | R3361 image | Status |
| --- | --- | --- | --- | --- | --- |
| 0x3FD0 | Format marker, "new format" (41 words per block) | 1111 | 1111 | 1111 | verified |
| 0x3FE0 | Model code, high word (don't change) | 0003 | 0003 | 0003 | verified |
| 0x3FE2 | Model code, low word: 261A/B or 361A/B | 261B / 361B | 261B | 361B | verified |
| 0x3FE4 | Controller board: set to 1111 only if the board is installed, otherwise the analyser freezes at boot | 1111 | 0000 | 0000 | verified (firmware) |
| 0x3FE6 | OBW/ADJ option | 2222 | 2222 | 2222 | verified |
| 0x3FE8 | Gated sweep option | 3333 | 0000 | 0000 | verified (firmware) |
| 0x3FEA | Serial I/O option | 4444 | 0000 | 0000 | verified (firmware) |
| 0x3FEC | Preselector option (the word exists in the firmware; whether the hardware exists in this generation is unverified) | 5555 | 0000 | 0000 | verified (firmware) |
| 0x3FEE | Hardware variant flag ("new synthesizer"): sets one RF-block control bit and a different default parameter. Not in the boot banner. Don't change | 6666 | 6666 | 0000 | unverified |
| 0x3FF0 | Recall speed NORMAL/FAST, a user setting toggled from the Recall Speed menu (not an option) | 7777 | 0000 | 0000 | verified (firmware) |
| 0x3FF2 | Multi marker option | 8888 | 8888 | 8888 | verified |
| 0x3FF4 | MKR DSP display preference, toggled by the user (shifts the marker readout) | 9999 | FFFF | FFFF | unverified |
| 0x3FF6 | Printer option | AAAA | 0000 | FFFF | verified (firmware) |
| 0x3FF8 | Settling-delay flag: selects a longer delay (10 000 instead of 2 000 units) in one sweep-start path. No menu can set it | BBBB | FFF7 | FFFF | unverified |
| 0x3FFA | Power Averaging option (also needs a ROM build flag) | CCCC | FFFF | FFFF | verified (firmware) |
| 0x3FFC | CDMA measurement option (also needs a ROM build flag); when set it hides OBW/ADJ, Multi Marker and Power Averaging in the banner | DDDD | FFFF | FFFF | verified (firmware) |
| 0x3FFE | Quasi-peak (QP) detector for EMI work, inferred from the QP detector and QP bandwidth code | EEEE | FFAA | FFFF | unverified |

"Verified" means checked on the unit (OBW/ADJ and Multi Marker were enabled by hand) or read directly from the firmware.
The Power Averaging and CDMA entries also depend on two build flags in the ROM (CPU addresses 0x43DB8 and 0x43DBA), both
0000 in the firmware image examined, so that ROM would not list them at boot even with the EEPROM words set.

The R3261 image holds `FFF7` at 0x3FF8 and `FFAA` at 0x3FFE. No firmware routine writes either value, and since the firmware
only compares against exact codes, neither enables anything. How they got there cannot be told from the firmware.

## Tracking generator calibration

An analysis of the firmware, the EEPROM and the maintenance manual found no stored TG level or flatness
calibration: the TG is leveled by an analogue ALC loop. See [docs/tg_calibration_findings.md](docs/tg_calibration_findings.md).

## Scripts

| Script | What it does |
| --- | --- |
| `r3261_measure.py` | `selftest`, `track` (splitter ratio R(f)), `measure` (analyser errors, writes `corrections.csv`), `recompute` |
| `r3261_eeprom_tool.py` | Offline EEPROM image tool: `check`, `patch` (apply `corrections.csv`, fix checksum), `diff`, `writelist`, `split` |
| `r3261_gpib_eeprom.py` | Backup, write and verify the EEPROM over GPIB with the instrument's memory commands |
| `r3261_verify.py` | After the write: measure the analyser against the meter again (splitter method) |
| `r3261_direct.py` | Independent check without the splitter: sensor and analyser on the same cable end, one after the other |
| `r3261_compare_raw.py` | Compare two `measure_raw.json` runs point by point to see what is reproducible |
| `r3361_tgflat.py` | R3361 tracking generator flatness with the power meter (zero span, stepped centre frequency) |
| `r3361_tglevels.py` | TG level-control test: does the output follow the level setting at each frequency? |
| `docs/make_tg_plot.py` | Redraws the TG plot from the CSV files in `data/` |
| `docs/make_eeprom_map.py` | Redraws the EEPROM map |

## Bench

GPIB addresses are the defaults and can be changed with options (`--help`).

| Instrument | GPIB | Used for |
| --- | --- | --- |
| HP 8642A | 1 | 30 MHz reference level (alternatively Anritsu MG3700A) |
| Anritsu MG3700A | 23 | VSG, up to 3 GHz |
| HP 8671B | 26 | 2000-3600 MHz |
| HP E4418 + 8481A | 18 | power meter, the reference |
| Advantest R3261 / R3361 | 27 | unit under test |
| Efratom FRK-HLN 10 MHz Rb standard (high-stability, low noise) | n/a | external reference for every instrument that has a reference input; calibrated against a GPSDO |

Plus a precision 10 dB pad (Weinschel) on the generator output, a 2-way resistive splitter for `track` /
`measure` / `verify`, and good cables. The splitter ratio is measured with `track`; the pad is part of the
generator side so that both splitter arms see the same signal.

## Procedure

1. Back up the EEPROM, twice if you like. Keep the file safe.
   `python r3261_gpib_eeprom.py backup --out backup.bin`
2. Check the bench: `python r3261_measure.py selftest`
3. Measure the splitter ratio: `python r3261_measure.py track`
4. Measure the analyser: `python r3261_measure.py measure` (writes `corrections.csv`)
5. Patch the image and check it:
   `python r3261_eeprom_tool.py patch backup.bin new.bin --csv corrections.csv`
   `python r3261_eeprom_tool.py check new.bin`
   `python r3261_eeprom_tool.py diff backup.bin new.bin`
6. Write it: `python r3261_gpib_eeprom.py write new.bin --backup backup.bin`
7. Power-cycle the analyser and check that it starts up normally.
8. Verify: `python r3261_verify.py`, and independently `python r3261_direct.py --loss 11`

To undo a write, take a fresh backup of the current state and write the original `backup.bin` as the image.

Run each script with `--simulate` first. Every run writes a log file and tagged copies of its result files
(`<command>_<model>_<serial>_<date>...`) so earlier runs are never overwritten.

> **Warning.** Step 6 writes to the instrument's calibration EEPROM. The script only writes the changed words in
> 0x0000-0x0521, writes the checksum last, refuses to run unless the live EEPROM equals your backup, and never
> touches the model code or option words. Even so: use it at your own risk and keep the backup.

## Results

* **R3261B (originally an R3261A, modded to B):** 2700-3600 MHz data measured and written; the error at 3 GHz was
  1.2 to 2.3 dB high before.
* **R3361B (originally an R3361A, modded to B):** measured, patched and verified within about
  ±1 dB with the power meter; the shape of the correction repeats to a few hundredths of a dB where the
  connections were good. This unit has a history of repairs (damaged screws, rebuilt tracking generator), so its
  original EEPROM contents were not trusted either.

**Compared with the factory specification** (maintenance manual, R3261B specifications; the R3361 shares them, and the manufacturer's data sheet gives the same figures):

| Item | Specification |
| --- | --- |
| Frequency response (log mode, 10 dB input attenuator, 20 to 30 °C) | ±0.5 dB, 100 kHz to 2 GHz; ±1.0 dB, 9 kHz to 3.6 GHz |
| Input attenuator switching accuracy (relative to 10 dB) | ±1.0 dB below 2.0 GHz; ±1.5 dB below 3.6 GHz |

* Before the correction, the R3261B read 1.2 to 2.3 dB high at 3 GHz, outside the ±1.0 dB frequency response specification.
* The R3361B results after the corrections from these scripts were applied (about ±1 dB) are at the limit of the ±1.0 dB frequency response specification and well inside the ±1.5 dB attenuator switching specification. The possible refinement to about ±0.3 dB would bring it comfortably inside both.
* The method itself has an uncertainty of about ±0.2 dB (mismatch between sensor and analyser input, plus reproducibility). Treat the results as a check against the specification, not as a calibration certificate.
* **Traceability, amplitude:** the HP 8481A power head has not been to a calibration lab since it left the factory. It was bought used and carries no calibration stickers. Its calibration factors are taken as correct, so the level results are not traceable to a standard, and the ±0.2 dB figure above does not include the power head's own uncertainty.
* **Traceability, frequency:** every instrument with an external reference input (signal sources and the Advantest analysers) is locked to an Efratom FRK-HLN (high-stability, low noise) 10 MHz rubidium frequency standard, which has been calibrated against a GPSDO. Anything frequency related can be vouched for.

## Tracking generator (R3361B)

> # ⚠️ THIS IS A WORK IN PROGRESS!
> The TG hardware analysis below is **not finished**. The cause of the 2.9 GHz limit is **not established**; the
> hypotheses are unverified and nothing has been measured on the TG board yet. Expect changes.


`r3361_tgflat.py` puts the analyser in zero span and steps its centre frequency, so the TG puts out a CW signal at
that frequency; the E4418 reads it through a 6 dB pad. `r3361_tglevels.py` repeats this at several level settings.
Specification: R3361A TG to 2.6 GHz, R3361B to 3.6 GHz; flatness ±0.7 dB to 1 GHz and ±2.0 dB overall.

![TG output versus frequency and level test](docs/r3361b_tg_plot.png)

* The output falls smoothly from about +0.6 dBm at 1-2 GHz to -1.5 dBm at 2.9 GHz, then steeply to -13.2 dBm at
  3.6 GHz.
* Relative to the 30 MHz level (+0.17 dBm) the TG is within ±2.0 dB up to about 2.9 GHz; above that it is out of
  spec (13.4 dB at 3.6 GHz).
* Up to 2.9 GHz the output follows the level setting, so the ALC works. Above 3.0 GHz it no longer does, and from
  3.3 GHz up the output is the same at every setting.
* **Cause not established (work in progress):** The TG of this unit was rebuilt. The output amplifier has five gain
  positions. Two at the input (U2, U1) are presumably the original MAR-7 MMICs, partly hidden under two large dark bodies that the silkscreen labels R1 and R52
  (not yet verified; the square pad next to one of them may have been re-worked). The first FET position (Q1) now holds an MMIC
  marked V81, probably the Mini-Circuits GVA-81+, and the second (Q3) an MMIC whose marking is unreadable. The output
  stage position (Q5), next to the ceramic output filter, is bridged with copper foil. The signal path runs from the
  input at the bottom of the board to the output at the top, through the white ceramic filter (THP219) to the TG N
  connector. The evidence points to a hardware problem: the ALC loses control above about 2.9 GHz. No firmware or
  calibration change can fix this, because neither the EEPROM nor the firmware holds any TG level or flatness data (see
  [docs/tg_calibration_findings.md](docs/tg_calibration_findings.md)). The ALC control voltage has not been probed, so
  "out of range" is an inference from the measured behaviour.
  What is known about the original: a [repair thread on an R3361A](https://www.eevblog.com/forum/testgear/advantest-r3361a-spec-an-tg-output-10db-low-help!/msg511319/#msg511319) with the output amplifier schematic shows two MAR-7 MMICs
  followed by three GaAs FET stages (Q1 2SK878, Q3 2SK571 and the output stage Q5, an NEC NE900075 in package 75). The
  manual's level chart shows +4, +18, +9 and +9 dB for U2, U1, Q1/2 and Q3/4, and "-7 dB" at Q5/6 and the low-pass filter
  (unclear which of the two carries it; the chart numbers also do not match the MAR-7 datasheet, so treat them with
  care). The bridged stage therefore may or may not have been a net gain stage, so a gain shortfall is a hypothesis, not
  an established cause. The manual specifies the same TG design for R3361A (9 kHz to 2.6 GHz) and R3361B (9 kHz to 3.6
  GHz, flatness +/-2.0 dB over the full range), and the TG troubleshooting chapter is shared, so an A/B hardware
  difference is possible but not indicated; the manual has no TG parts list. The unit was probably repaired as a 2.6 GHz
  A model and later converted to a B. Open question: the MAR-7 is only specified to 2 GHz; whether the B uses a
  different MMIC there is unknown.
  Planned tests (see the findings doc, section 4): the ALC CONT board Q2 emitter voltage versus frequency, the YTO
  drive at the TG LO input up to 7.6 GHz, the level before and after the low-pass filter, and the DC conditions of
  every MMIC.

No TG calibration data was found: it is not in the EEPROM and not in the firmware.

## GPIB notes

* TG codes (instruction manual tables 7-2 and 7-3, confirmed on the instrument): `TG` / `TG?`, `TGL-10DB` / `TGL?`,
  `ZS` (zero span, `SPM?` returns 3).
* Undocumented memory commands: `$[R/W][M/S][B/W/L][H][ADDRESS],[DATA]`. These scripts only use word access to
  main memory, `$RMWH` and `$WMWH`. The `S` variant is unknown; avoid it.
* The correction EEPROM is at 0x1A0000; the battery-backed SRAM at 0x180000 holds the user calibrations and
  SAVE/RECALL data.

## Requirements

Python 3.8 or newer, `pyvisa` with a working VISA backend and GPIB adapter (developed with a Keysight 82357B), and
optionally `matplotlib` for the plots (`pip install -r requirements.txt`).

## Credits

The undocumented memory commands come from the Advantest group on groups.io. Written with Claude (Anthropic).

## License

BSD 2-Clause, see `LICENSE`.
