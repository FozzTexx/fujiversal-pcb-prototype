## PCjr adapter

Puts the Universal-proto-v1 ISA card on the IBM PCjr's I/O channel (the sidecar connector), with
pass-through to further sidecars.

* **J1**, the PCjr I/O channel: an AMP 532771-2 receptacle on the bottom face (toward the PCjr) and
  an AMP 532773-2 pin shroud on the top face (toward the next sidecar), pressed together through the
  board as on the jr-IDE. Every one of the 60 pins passes through.
* **J2**, an 8-bit ISA socket straddling the top tab, as on the MSX and CoCo adapters. The card plugs
  in in line with the adapter.
* **J3 / U1**: 5 V from a USB-C supply (no data) and a TPS2116 priority mux. The card runs from USB-C
  whenever it is plugged in, else from the PCjr's +5 V, which all sidecars share (about 400 mA).
* ISA CLK is held low through 1k: the card firmware reads a stopped clock as a PCjr, and then drives
  the PCjr's -CARD SLCTD from its AEN pin.

A stock PCjr sends D0000-EFFFF to the cartridge slots only (PROM ZM56 on the main board), so set the
card's ROM jumpers to CC000 (the default) or C8000.

### PCjr I/O channel

IBM PCjr Technical Reference p.2-22. The jr-IDE and BackBit PCjr 512KB sidecars agree on all 60 pins.

| Pin | A | B | | Pin | A | B |
|---|---|---|---|---|---|---|
| 1 | D0 | D1 | | 16 | A14 | A15 |
| 2 | +12V | D2 | | 17 | A16 | GND |
| 3 | D3 | D4 | | 18 | GND | A17 |
| 4 | D5 | GND | | 19 | A18 | A19 |
| 5 | D6 | D7 | | 20 | -IOR | GND |
| 6 | +5V | A0 | | 21 | -IOW | -MEMR |
| 7 | A1 | A2 | | 22 | GND | -MEMW |
| 8 | A3 | GND | | 23 | HLDA | ALE |
| 9 | A4 | A5 | | 24 | CLK | GND |
| 10 | GND | A6 | | 25 | RESET | IO/-M |
| 11 | A7 | A8 | | 26 | +5V | READY |
| 12 | A9 | -DACK0 | | 27 | -HRQ | -CARD SLCTD |
| 13 | A10 | A11 | | 28 | IRQ1 | GND |
| 14 | DRQ0 | A12 | | 29 | IRQ2 | IRQ7 |
| 15 | A13 | GND | | 30 | Reserved | AUDIO IN |

The card uses D0-D7, A0-A19, the four strobes, ALE, RESET, READY, -CARD SLCTD, IRQ2, IRQ7, +5V and
GND; the rest only pass through. -CARD SLCTD (p.2-28) is pulled down, open collector, by an adapter
selected with address and IO/-M.

### Board

Four layers: signals, GND, +5V, signals. JLCPCB files are in `exports/` (gerbers, BOM and CPL for the
SMD parts, with rotations measured against each part's EasyEDA footprint); the schematic, layout views
and 3D renders are in `docs/`. J1 and J2 are fitted by hand. The AMP body outline and its two posts
follow the jr-IDE's package; in the renders J1 and J2 are stand-in models (`3d/README.md`).

### Shell

`case/` holds a two-piece printed shell. Its windows pass the AMP connector through both faces, a slot
in the north wall passes the ISA tab, and the USB-C is in the east wall. See `case/case-spec.md`;
nothing in it has been measured yet.

### Build

`tools/build.sh` regenerates the schematic and board from `tools/gen.py`, routes it with Freerouting
2.4.1, checks DRC with schematic parity, writes `exports/` and `docs/`, and rebuilds the shell
(`tools/case.sh`). Needs KiCad 10, Java and OpenSCAD. Edit
`tools/gen.py`, not the KiCad files.
