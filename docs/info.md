<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

`tt_um_eye_spi` is a **digital** Tiny Tapeout 1×1 coupon that estimates light by timing how long a charged I/O pad takes to trip after being released to Hi-Z. The pad ESD / junction photocurrent (and any board leakage) bleeds the voltage; clear epoxy packages make ambient / phone-LED light more useful.

**Sequence (per active sense pin):**

1. Drive the pad to the programmed polarity (`CHARGE_HIGH`) for `CHARGE` clocks.
2. Release OE (true Hi-Z on that `uio` bit).
3. Wait `SETTLE` clocks.
4. Count until the synchronised input equals the trip level for `TRIP_N` consecutive samples, or until `TIMEOUT`.

Two pins (`uio[6]` = A, `uio[7]` = B) support single-ended and differential modes (subtract or fixed-point ratio). Repeats are clamped to 1/2/4/8 and averaged by right-shift.

Configuration and readout are **SPI-only** (Mode 0, 16-bit frames `{R/W, addr[6:0], data[7:0]}`). Status bits also appear on `uo[1:3]`.

`rst_n` is asynchronous: every register and output is defined after reset (ID/version readable, sense OE off, counters zero, sticky cleared). There is no reliance on power-up X.

**Limits (honest):** this is not a calibrated photodiode frontend. Demoboard pulls can dominate photocurrent. “Gain” knobs are timing/threshold/repeat digital controls only.

### Quiet pins and physical-mod fallback

Sense **must** use bidirectional pins. This design picks **`uio[6]` / `uio[7]`** to avoid the 7-segment loads on `uo[*]` and typical DIP/button traffic on many `ui` lines. SPI uses `ui[0:2]` (CS/SCK/MOSI) and `uo[0]` (MISO), similar to `tt-qr-spi`’s SPI inputs.

If measurement still fights a pull or neighbour net: cut/lift that path on the demoboard or wire a foil electrode to the sense pad. Prefer documenting the mod over pretending the stock board is quiet.

### GDS artwork (planned)

Phase 2: simple **eye** metal/fill artwork on the same 1×1. Not required for digital bring-up.

## How to test

1. Select the project; clock ~10 MHz (or your demoboard default).
2. Hook SPI: `CS_n`/`SCK`/`MOSI` on `ui[0:2]`, read `MISO` on `uo[0]`.
3. Read ID `0xE1` at addr `0x00`.
4. Program `MODE` / enables / timings; write CTRL bit0 to start.
5. Cover the die (or foil) → longer counts; shine a phone LED → shorter counts (charge-high).
6. Compare A vs B in differential mode if one pad is shielded / dark-referenced.

RTL:

```sh
cd test
pip install -r requirements.txt
make -B SIM=icarus
```

## External hardware

- SPI master (MCU / FTDI / Raspberry Pi). Keep SCK ≤ clk/4.
- Optional: foil or board pour as larger electrode tied to `uio[6]` / `uio[7]`.
- Optional: demoboard cut to remove a fighting pull.
- No analog `ua` pins; no external HV.
