# Does the R3361 tracking generator use stored calibration data?

**Short answer: no evidence of any.** The TG level and flatness are set by an analogue ALC loop.
Neither the EEPROM nor the firmware holds a TG flatness or level table, and the manual describes
a TG controller that has no memory of its own. The firmware analysis is partial (see Limits).

## 1. What the maintenance manual says (section 3.3.12, pp. 3-24 to 3-27, and 3-28/3-29)

- Signal path: the TG mixes the 4.066 GHz second IF with the YTO (4 to 7.6 GHz). An output
  amplifier with detector, attenuator and ALC follows.
- Flatness: the ALC combines a SLOPE voltage and the detector (DET) voltage and drives the ALC
  modulator with the sum. This keeps level and frequency response constant. It is analogue
  leveling, not a table.
- Output level: set in 5 dB steps by relays K1 to K4, plus the ALC voltage (Table 3-9).
- TG controller: a latch IC plus a D/A converter. The latch carries the attenuator, TG on/off
  and ALC band bits. The D/A fine-tunes the reference of the 4 GHz oscillator. There is no TG
  EEPROM, so the rumour that the TG holds its own EEPROM has no support.
- TG FREQ CAL AUTO / MANUAL and TG TRACKING compensate tracking *frequency* error (a value
  000H to FFFH into that D/A, per RBW band: 1 kHz, 300 Hz, 100 Hz, 30 Hz). They do not correct level.
- Memory map (Table 3-10): the mother-board E2ROM (1A0000 to 1A3FFF) holds the RF
  frequency-characteristic compensation data. CAL data and SAVE/RECALL settings are in
  battery-backed SRAM (180000 to 183FFF).

## 2. What the firmware shows

Image: 512 KB, 68000 code. The two 256 KB halves of the file are swapped relative to the CPU
map (reset vectors at file offset 0x40000: SP 0x138FFE, PC 0x3116).

Every reference in the code to the EEPROM range 1A0000 to 1A3FFF was scanned. Only these exist:

| EEPROM offset | Use |
| --- | --- |
| 0x0000 to 0x0521 | SA level correction: six attenuator blocks, 41 points each, plus checksum |
| 0x3EF0 | Variant flag (`CDCD` marks the C/D versions) |
| 0x3F20 and up | 8-byte-per-RBW values, used by the noise/Hz marker (blank in the images examined) |
| 0x3FA0 | Flag word (`1111`) used by a calibration sequence |
| 0x3FD0 to 0x3FFF | Format marker, model code, option words |

- The only routine that writes the EEPROM is a write-and-verify word writer. It is called only
  for the option/model words and the "Forced EEPROM initialize" area, never for the correction
  data and never for anything TG-related.
- The TG presence check (model code 0x3361A to 0x3361E) has three callers. They are the key
  handlers for TG level, FREQ CAL AUTO/MANUAL and TG off. These are user-interface and state-machine
  code. FREQ CAL AUTO runs as a calibration state machine. No loop was found that feeds a
  frequency-indexed table to the TG.
- At power-up the battery SRAM is checked against a signature string. If it fails, it is
  re-initialised from ROM defaults.

Model codes seen in the firmware: R3261A/B/C/D, R3361A/B/C/D, plus AN/CN/NK/K variants.

## 3. Consistency with the measurements

On the R3361B the TG output follows the level setting up to about 2.9 GHz, loses control from
about 3.0 GHz, and above 3.3 GHz is the same at every setting (see the README, Tracking
generator section). That is the behaviour of a leveling loop that has run out of range. A
stored correction could not produce it.

## 4. Conclusion and next steps

The 3361B with the rebuilt TG (MMICs instead of the GaAs power FETs) has a hardware problem: the ALC loses
control above about 2.9 GHz. No firmware or calibration change can fix it. "Out of range" is inferred from the
measured behaviour; the ALC control voltage has not been probed.

Hardware as found: the signal path runs from the input at the bottom of the board to the output at the top, through
the white ceramic filter to the TG N connector. The GaAs power FET stages were replaced by two MMICs. The first one, nearest the input, is marked V81, which matches the
Mini-Circuits GVA-81+ (DC to 6 GHz, typically 10.0 dB gain at 2 GHz, 9.3 dB at 3 GHz, 8.7 dB at 4 GHz, P1dB about
+19 dBm); the other marking is unreadable. The topmost power FET position, next to the ceramic filter, is bridged with
copper foil, so the TG has one gain stage less than the original.

Probable cause: the gain tilt of the MMICs (about 2.5 dB between 2 and 4 GHz) is too small to explain a loss of more
than 10 dB. The leading hypothesis is a gain and drive shortfall: with a stage missing and MMICs in place of power
FETs, the ALC has no headroom left at the frequencies where the mixer output is weakest. Other candidates are the
bias of the MMIC stages (the bias components were designed for the FETs), the mixer drive from the YTO, the
mixer/output module, the low-pass filter and the detector.

Suggested measurements:
1. Probe the ALC control line (ALC CONT, J1-9 on the output amplifier board) while sweeping the TG. If it is
   pinned at a rail above about 2.9 GHz, the loop has run out of range.
2. Measure the power at the input of the first MMIC against frequency, and the gain of each stage.
3. Check the supply voltage and current of each MMIC against the datasheet.
4. Consider restoring the missing gain stage at the bridged position, with the bias network adapted to the part.

## Limits

Not every I/O write in the sweep loop was traced. The conclusion rests on the EEPROM access map,
the TG code paths found, the manual's architecture and the measurements. A hidden SRAM table is
not strictly excluded, but nothing points to one.
