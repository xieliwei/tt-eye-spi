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
3. Wait `SETTLE` clocks. Use at least 2; the pin is synchronised by two flops.
4. Count until the input has matched the trip level for `TRIP_N` clocks in a row, or until `TIMEOUT`.

`CHARGE`, `SETTLE`, and `TIMEOUT` are 8-bit (0 is treated as 1). Full scale is 255 clocks: 25.6 µs at 10 MHz. Clock slower if a dark pad never trips inside that window. Repeats are clamped to 1/2/4/8; `COUNT_A` / `COUNT_B` are the right-shift average of those samples.

Two pins (`uio[6]` = A, `uio[7]` = B). Modes: `0` A, `1` B, `2` A then B, `3` signed A−B, `5` interleave (same sequence as repeated mode 2). Mode `4` is reserved: the ratio divider is not fitted, and a mode-4 run measures A only. `EN_A` / `EN_B` skip a pin. If nothing is enabled, the run writes zeros and leaves min/max alone.

| Addr | R/W | Name |
|------|-----|------|
| `0x00` | R | ID `0xE1` |
| `0x01` | R | VERSION `0x03` |
| `0x02` | R/W | bit0 start, bit1 continuous, bit2 abort (readback is bit1) |
| `0x03` | R/W | MODE[2:0], EN_A bit3, EN_B bit4, CHARGE_HIGH bit6 |
| `0x04` | R/W | CHARGE |
| `0x05` | R/W | SETTLE |
| `0x06` | R/W | TIMEOUT |
| `0x07` | R/W | REPEATS[3:0], TRIP_N[7:4] |
| `0x08` | R | busy, done, timeout_sticky, sticky_valid |
| `0x09` | R | COUNT_A |
| `0x0A` | R | COUNT_B |
| `0x0B` | R | RESULT |
| `0x0C` | R | RESULT_S (signed A−B) |
| `0x0D` | R | STICKY_MIN |
| `0x0E` | R | STICKY_MAX |
| `0x0F` | W | bit0 clear timeout sticky and min/max |

RESULT is captured when DONE rises: A, B, or the signed difference. RESULT_S is always the signed difference of the two averages. Sticky min/max track RESULT, signed in mode 3 and unsigned otherwise. Clear them when changing mode. A CTRL write always stores CONTINUOUS from bit1. Abort releases the pad and does not set DONE.

Configuration and readout are **SPI-only** (Mode 0, 16-bit frames `{R/W, addr[6:0], data[7:0]}`). Status bits also appear on `uo[1:3]`.

`rst_n` is asynchronous: every register and output is defined after reset (ID/version readable, sense OE off, counters zero, sticky cleared). There is no reliance on power-up X.

**Limits (honest):** this is not a calibrated photodiode frontend. Demoboard pulls can dominate photocurrent. The “gain” knobs are charge, settle, timeout, trip persistence, repeats, polarity, and which pad you measure. Counters are 8-bit because a 16-bit datapath plus the ratio divider did not place on one tile.

### Quiet pins and physical-mod fallback

Sense **must** use bidirectional pins. This design picks **`uio[6]` / `uio[7]`** to avoid the 7-segment loads on `uo[*]` and typical DIP/button traffic on many `ui` lines. SPI uses `ui[0:2]` (CS/SCK/MOSI) and `uo[0]` (MISO), similar to `tt-qr-spi`’s SPI inputs.

If measurement still fights a pull or neighbour net: cut/lift that path on the demoboard or wire a foil electrode to the sense pad. Prefer documenting the mod over pretending the stock board is quiet.

### GDS artwork (planned)

Phase 2: simple **eye** metal/fill artwork on the same 1×1. Not required for digital bring-up.

## How to test

1. Select the project; clock ~10 MHz (or your demoboard default).
2. Hook SPI: `CS_n`/`SCK`/`MOSI` on `ui[0:2]`, read `MISO` on `uo[0]`.
3. Read ID `0xE1` at addr `0x00`.
4. Program `MODE`, enables, `CHARGE`, `SETTLE`, `TIMEOUT`, and trip/repeats; write CTRL bit0 to start. Set bit1 in that same byte for continuous, bit2 to abort.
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
