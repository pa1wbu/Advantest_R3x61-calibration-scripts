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

> # ⚠️ THIS IS A WORK IN PROGRESS!
> This section is **not finished**. Nothing has been measured on the TG board yet; the cause of the 2.9 GHz limit is
> **not established** and everything below the first paragraph is hypothesis or a plan.

The 3361B with the rebuilt TG has a hardware problem: the ALC loses control above about 2.9 GHz. No firmware or
calibration change can fix it. "Out of range" is inferred from the measured behaviour; the ALC control voltage has
not been probed.

Hardware as found: the signal path runs from the input at the bottom of the board to the output at the top, through
the white ceramic filter (THP219) to the TG N connector. There are five gain positions:

| Position | Original | This unit |
|---|---|---|
| U2 | MAR-7 | small black plastic MMIC next to the large dark body labelled R52 (same in original-unit photos); presumably original and working, not yet inspected on this unit |
| U1 | MAR-7 | small black plastic MMIC next to the large dark body labelled R1; presumably original and working, not yet inspected on this unit. The square pad with vias next to it is clean in the unmodified photo but has a solder smear on this unit, so U1 may have been replaced. A blue component beside the U1/C1 silkscreen in the unmodified photo is not visible on this unit (may be hidden) |
| Q1 | 2SK878 stage | MMIC marked V81, matching the Mini-Circuits GVA-81+ (DC to 6 GHz, typically 10.0 dB gain at 2 GHz, 9.3 dB at 3 GHz, 8.7 dB at 4 GHz, P1dB about +19 dBm) |
| Q3 | 2SK571 stage | MMIC, marking unreadable |
| Q5 | NE900075 stage | bridged with copper foil |

The history is unknown; a likely sequence is a repair as a 2.6 GHz R3361A, later converted to a B.

### What the original looks like

* A repair thread on an R3361A (EEVblog, "Advantest R3361A spec an TG output 10dB low") shows five stages in the output
  amplifier: two MAR-7 MMICs (U1, U2) and three GaAs FET stages. Q1 is a 2SK878, Q3 a 2SK571 and Q5, the output
  stage, an NEC NE900075 (package outline 75, 400 um gate). The thread author first looked for an NE900175 (750 um) as a substitute but fitted a new NE900075. Each FET has
  a 2SA1162 PNP bias transistor. Q5 has an RC feedback from drain to gate.
* The NE9000 series datasheet (0.5 um GaAs MESFET, Ku-band) gives S21 of about 8.7 dB at 3 GHz and 7.9 dB at 4 GHz for
  the NE900000 at 8 V and 50 mA (the die of the NE900075), and P1dB of about +20 dBm. The NE900100 (the 750 um die, used in the NE900175)
  gives about 11 dB at 3 GHz and P1dB about +23 dBm. These are bare-device figures, not the board's.
* The level chart in the manual (section 6.3, p. 6-10) shows U2 +4 dB, U1 +18 dB, Q1/2 +9 dB, Q3/4 +9 dB, then "-7 dB"
  at Q5/6 and the low-pass filter, and -2 dB at the detector. It is unclear whether the -7 dB belongs to the Q5/6 stage
  or to the filter. The datasheet figures suggest Q5 is a gain device, so the chart cannot be taken as proof that the
  bridged stage was net lossy. The estimate "the bridged stage was worth 8 to 9 dB at 3 GHz" is therefore uncertain.
  Supporting evidence that Q5 matters for the output level: in the thread a faulty Q5 (suspected short, not confirmed)
  made the TG about 10 dB low (-12 dBm at a 0 dBm setting), a few dB more at the high end, and replacing it with a
  new NE900075 fixed the unit. By the owner's account, the unmodified TG photographed for comparison with this unit
  had only its Q5 replaced, so its other stages are factory-built.
* Specifications (maintenance manual, sections 2.4 and 2.6): R3361A TG 9 kHz to 2.6 GHz, flatness +/-2.0 dB to
  2.6 GHz; R3361B TG 9 kHz to 3.6 GHz, flatness +/-2.0 dB to 3.6 GHz, level switching +/-3.0 dB to 3.6 GHz, TG leakage
  at most -100 dBm to 3.6 GHz. The TG theory and troubleshooting sections are common to both models. The manual has no
  TG parts list (the TG belongs to the RF block, which has only a circuit diagram), so a hardware difference between A
  and B cannot be excluded, but nothing in the manual indicates one.

### Figure 3-18 of the maintenance manual (output amplifier block diagram, p. 3-25)

* Five amplifier symbols in series: U2, U1, Q1,2, Q3,4 and Q5,6, then the low-pass filter, a detector, four relay
  attenuators (K1 to K4) and the TG output. The figure is labelled 9 kHz to 3.6 GHz and shows one set of stage labels
  only, so it does not distinguish A and B models.
* "Q1,2", "Q3,4" and "Q5,6" are stage labels: each is a FET (Q1, Q3, Q5) with its PNP bias transistor (Q2, Q4, Q6).
  They are not alternative parts.
* "15 dB (B)" and "15 dB (A)" are the two 15 dB attenuator pads (relays K1 and K2) of the 5 dB step chain, not model
  names. Table 3-9 lists the relay combinations for 0 to -50 dBm (relay driving voltage -12 V when ON).
* The detector sits after the low-pass filter and before the relay attenuators. At 0 dBm all relays are off, so the
  loop regulates the level at the end of the amplifier chain. A gain shortfall at the top of the band shows up as a
  detector error.
* The detector output goes to the ALC CONT board (BLC-015680) at J1-9 ("DET to ALC CONT"). J1-9 is therefore the
  detector voltage, not the ALC control voltage. The control-voltage test point is the Q2 emitter on the ALC CONT
  board (section 6.3, p. 6-9). Probing J1-9 as well shows the detected level the loop is trying to hold.

### Schematic details (output amplifier BED-015986)

The schematic was posted by a forum member in the EEVblog thread
[Advantest R3361A spec an TG output 10dB low](https://www.eevblog.com/forum/testgear/advantest-r3361a-spec-an-tg-output-10db-low-help!/msg511319/#msg511319)
(this repository only links to it and does not reproduce it). The notes below are read from that drawing.

* Chain: IN, C28 (1 uF), U2, C1 (1 uF), U1, R3 (180 ohm) with C3 (3 pF) in parallel, C4, Q1, C8, Q3, C12, Q5, C16,
  THP219. The THP219 therefore follows Q5 directly, and the "-7 dB" in the manual's level chart is probably mostly the
  filter loss (not proven).
* Each FET stage has drain-to-gate feedback (490 ohm around Q1 and Q3, 320 ohm around Q5) and an active bias with a
  PNP transistor (Q2, Q4/Q9, Q6) that sets the drain at about 3 V. The "3V" marks on the drawing are drain voltages
  set by that bias, not supply rails; the rails are -15 V and +15 V. MMICs fitted in place of the FET stages need their
  own device voltage and current from a bias resistor or choke.
* R1 and R52 (320 ohm) are drawn in dashed boxes across the two MAR-7 stages, so they are probably external
  feedback resistors that lower and flatten the MAR-7 gain; the large dark bodies on the board carry these
  designators on the silkscreen (an earlier version of these notes wrongly called them coupling capacitors; C28 and C1
  are the small chip capacitors next to them).
* R3/C3 is a high-frequency boost: the zero is at about 295 MHz and C3 is about 18 ohm at 3 GHz, so the series loss
  falls with frequency. If the repair removed or changed it, or the MAR-7s, the gain would tilt downward at the top of
  the band.
* R53 and R2 (470 ohm) bias U2 and U1. From +15 V (assumed) this gives about 23 mA at about 4 V, which matches the
  MAR-7 datasheet operating point (22 mA, about 4 V). If those resistors are original, the input stages were designed
  for a MAR-7-class part. The MAR-7 is guaranteed only to 2 GHz (typical gain 13.5 dB at 0.1 GHz, 12.5 dB at 1 GHz,
  11.0 dB at 2 GHz). Whether the B model uses a different MMIC is unknown.
* The manual's level chart (U1 at +18 dB) does not agree with the MAR-7's 13.5 dB maximum, so the chart numbers
  probably include other effects.

### Reference photos of original R3361A TGs (sharp photos of an unmodified A model, plus a partly overlapping set)

These photos came from other owners and are not reproduced here. What they show:

* **U2 and U1** are small black plastic-bodied MMICs tucked next to the large R52 and R1 bodies. The two 1206 chip
  capacitors between them form C1. The supply feed for each uses a colour-banded axial resistor (R53 and R2) and a
  small hand-wound choke (L11 and L1). A larger black square part with a blue marker sits between the two; it is
  not identified.
* **Q1, Q3 and Q5** are small ceramic-package FETs. Each sits in a U-shaped slot in the PCB on a raised chassis
  pedestal and has a source flange with a screw at each end (photos of a Q5 position with the FET removed show both
  screws; in fitted photos the big feedback-resistor body hides one of them). The big dark bodies beside each
  FET are the drain-to-gate feedback resistors (R4, R12 and R21). Q5 is marked NEC 9000 (NE900075 per the thread).
* **Body markings:** the big feedback-resistor bodies carry a value code: the one at Q5 reads "321" (320 ohm, matching
  R21 in the schematic) and the neighbour at Q3 starts "49" (490 ohm).
* **Q5 cell:** C16 (two chip capacitors in parallel) couples the drain to the THP219. The drain is fed through L9, a
  hand-wound toroid (small black core, roughly five turns by eye) that connects to the Q6 bias stage. Around it: Q6
  (SOT-23 PNP), a 6.8 uF 16 V tantalum (C31), chip resistors R22 to R25, R31 and R33 (470 ohm), a group of three
  axial resistors (R26 to R29), and R32 (banded axial).
* The **aluminium bars** between the stages are chamber walls (screw-down shield dividers), not FET clamps.
* The **three supply wires** to the BED-015986 board land on pads labelled "...5V" (the first character hidden under the
  wire, almost certainly +15 V), "DET" and "-15". U3 is an OP-07D, which needs both rails. So there is no separate
  5 V rail on this board: any MMIC that wants 5 V has to be fed from +15 V through a dropper resistor (about 93 ohm
  and 1.1 W for a GVA-84+ at 108 mA) or a small regulator, with the RF choke after it.
* The low-frequency limit matters: the TG covers 9 kHz to 3.6 GHz, so a replacement stage must be fed through a
  choke that still isolates at low frequencies, such as a toroid like L9. A small chip inductor tuned for 4 to 5 GHz
  shorts the supply path at low frequencies and kills the gain.

### Repair idea (not tried)

Remove the bridge at the Q5 position and fit an MMIC there on a small copper slug that fits the FET slot:
the slug carries the SOT-89 tab and centre lead as ground and heat path, its top level with the microstrip, held by
the two original flange screws (measure the screw spacing and the slot first). GVA-84+ (marking V84) is on hand as a candidate: fixed 5 V, about 108 mA, gain about
16 dB at 3 GHz and 14.6 dB at 4 GHz, P1dB about +20.5 dBm, so it also offers output power at the last stage. It adds
a lot of gain at low frequencies (about 24 dB at 100 MHz) that the ALC must absorb. Test first with a connectorised
evaluation module on coax pigtails, powered from a bench supply, before committing. Check for leftover stubs from the
removed FET matching network, and measure TG harmonics afterwards.

### Probable cause

The gain tilt of the MMICs (about 2.5 dB between 2 and 4 GHz) is too small to explain a loss of more than 10 dB that
starts sharply at 2.9 GHz. The candidates, none confirmed:
1. A gain and drive shortfall, if the bridged position was a gain stage: the ALC would have no headroom where the
   mixer output is weakest.
2. Low YTO drive to the TG mixer at the top of its range. A 3.6 GHz output needs the YTO at about 7.67 GHz.
3. The MMIC bias, since the bias components were designed for the FETs. How the V81 and the second MMIC are fed
   (resistor value, choke, rail) is unknown; a starved MMIC would lose gain and P1dB.
4. The low-pass filter, the mixer/output module or the detector.

### Suggested measurements

All use the manual's TG failure procedure (section 6.3, pp. 6-8 to 6-10) as the starting point.
0. DC first, before anything is modified: measure the voltage at the output pin of the V81 and of the second MMIC,
   and across their feed resistors, to get device voltage and current (GVA-81+ wants about 5 V and 103 mA). Note the
   positions of the GAIN1, GAIN2 and OFFSET2 trimmers on the ALC CONT board before touching anything.
1. ALC loop voltage (and, optionally, the detector voltage at J1-9 of the output amplifier): with PRESET, TG ON, zero span, RBW 1 MHz and TG level 0 dBm, measure the Q2 emitter voltage on the
   ALC CONT board (BLC-015680). At 1.8 GHz the manual gives -3.069 V at 0 dBm, -3.013 V at -1 dBm, -2.962 V at -2 dBm,
   -2.918 V at -3 dBm and -2.894 V at -4 dBm. Repeat at 2.5, 3.0 and 3.4 GHz. A voltage running away from the 1.8 GHz
   value above about 2.9 GHz means the loop has run out of range. R44 on that board adjusts the level to 0 dBm +/-0.5 dB.
2. YTO drive: the manual requires more than -7 dBm from the YTO/coupler over 4 to 7.6 GHz. Check the level at the TG LO
   input near 7.0 to 7.6 GHz. The 4.066 GHz oscillator output must exceed -13 dBm.
3. Gain: measure the level before and after the low-pass filter at 3.0 to 3.6 GHz. If it is already low before the
   filter, the amplifier chain is at fault; if it drops after the filter, the filter is.
4. Check U2 and U1: lift the R1/R52 bodies (or probe around them) to read the markings, and measure the DC voltage
   across R53 and R2 and at the device pins. Then measure the supply voltage and current of the V81 and the other
   MMIC against their datasheets.
5. If a gain stage is missing, consider restoring it at the bridged position with the bias adapted to the part.

## Limits

Not every I/O write in the sweep loop was traced. The conclusion rests on the EEPROM access map,
the TG code paths found, the manual's architecture and the measurements. A hidden SRAM table is
not strictly excluded, but nothing points to one.
