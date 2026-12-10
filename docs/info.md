<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

`tt_um_eye_spi` is a **digital** Tiny Tapeout 1×1 coupon that estimates light by timing how long a charged I/O pad takes to trip after being released to Hi-Z. The pad ESD / junction photocurrent (and any board leakage) bleeds the voltage; clear epoxy packages make ambient / phone-LED light more useful.

**Sequence (per active sense pin):**

1. Drive the pad to the programmed polarity (`CHARGE_HIGH`) for `CHARGE` ticks.
2. Release OE (true Hi-Z on that `uio` bit).
3. Wait `SETTLE` ticks. Use at least 2 at /1; the pin is synchronised by two flops, and those flops run on `clk`, not on the prescaler.
4. Count ticks until the synced input has matched the trip level for `TRIP_N` ticks in a row, or until `TIMEOUT`.

`CHARGE`, `SETTLE`, and `TIMEOUT` are 8-bit. A 0 in any of them is used as 1, so the range is 1..255. `TRIP_N` is 4-bit with the same rule, so 1..15. Charge, settle, timeout, trip persistence, and the decay count all advance on a prescaled tick from `0x10[1:0]`. `0` is /1 (reset value), `1` is /16, `2` is /256, `3` is /1024. The decay count stops at `TIMEOUT` and does not wrap. SPI still runs on `clk`. Repeats are clamped to 1/2/4/8; `COUNT_A` / `COUNT_B` are the right-shift average of those samples (eight samples of 255 sum to 2040, and the shift still fits in 8 bits).

Two pins (`uio[6]` = A, `uio[7]` = B). Output enable is high only on the pin being charged, and only during the charge window. Modes: `0` A, `1` B, `2` A then B, `3` signed A−B, `5` interleave (same A-then-B sequence as mode 2; `RESULT` is still A). Mode `4` does not compute a ratio. A mode-4 run measures A only and writes `COUNT_B` as 0. `EN_A` / `EN_B` skip a pin. If nothing is enabled, the run writes zeros and leaves min/max alone.

| Addr | R/W | Name |
|------|-----|------|
| `0x00` | R | ID `0xE1` |
| `0x01` | R | VERSION `0x05` |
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
| `0x0C` | R | RESULT_S (signed A−B, clamped) |
| `0x0D` | R | STICKY_MIN |
| `0x0E` | R | STICKY_MAX |
| `0x0F` | W | bit0 clear timeout sticky and min/max |
| `0x10` | R/W | PRE[1:0]: 0=/1, 1=/16, 2=/256, 3=/1024 |

RESULT is captured when DONE rises: A, B, or the clamped difference. RESULT_S is always that same clamped difference of the two averages, in every mode. The clamp is -128..+127. A wider gap stays on the rail: 0−200 comes back as -128 (`0x80`), and 200−0 comes back as +127 (`0x7F`). Sticky min/max track RESULT, signed in mode 3 and unsigned otherwise. Clear them when changing mode. A CTRL write always stores CONTINUOUS from bit1. Abort releases the pad and does not set DONE. On a timeout, the count register equals `TIMEOUT`. If the pin is already at the trip level, the count is `TRIP_N`−1 (0 when `TRIP_N` is 1).

Configuration and readout are SPI-only (Mode 0, 16-bit frames `{R/W, addr[6:0], data[7:0]}`). Status bits also appear on `uo[1:3]`.

`rst_n` is asynchronous: every register and output is defined after reset (ID/version readable, sense OE off, counters zero, sticky min `0xFF`, sticky max 0). There is no reliance on power-up X.

This is not a lux meter. There is no calibration and no linear current output. The junction you are timing is the pad ESD structure plus whatever leakage the board adds. Dark leakage and photocurrent are often the same order of magnitude, and temperature moves the dark count. A count that comes back equal to `TIMEOUT` is the rail: the pin did not trip. Darkness, pad leakage that is still too slow, and a pull that holds the pad all land on that same number. You cannot read past full scale.

Full scale at 10 MHz is 255 ticks: 25.5 µs at /1, 408 µs at /16, 6.528 ms at /256, 26.112 ms at /1024. The /1 window is short for a pad. Room light usually sits on the rail until you select /256 or /1024. The prescaler buys time. It does not make the reading proportional to lux.

The sense pins are `uio[6]` and `uio[7]`, so they miss the DIP pulls on `ui` and the 7-segment loads on `uo`. On the demoboard those two nets still go to the RP2040. Leave them as inputs and turn the pulls off. A pull that can source microamps will hold the pad, and the count will sit at `TIMEOUT` with the light on or off. If that happens, lift the pin or tie a foil to it on a wire nothing else drives.

The knobs are charge, settle, timeout, trip persistence, repeats, polarity, prescale, and which pad you measure. Counters are 8-bit because a 16-bit datapath plus the ratio divider did not place on one tile.

### Quiet pins and physical-mod fallback

Sense has to use bidirectional pins. `uio[6]` is SENSE_A and `uio[7]` is SENSE_B, chosen to stay off the 7-segment loads on `uo` and the DIP/button paths on `ui`. SPI is `ui[0]` CS_n, `ui[1]` SCK, `ui[2]` MOSI, and `uo[0]` MISO. Status is on `uo[1:3]`.

If a pull or a neighbour net still fights the measurement, lift or cut that path, or wire a foil electrode to the sense pad. Write down what you cut.

The die is 346.64 µm by 160.72 µm (one tile). Core area is 51967 µm². The 100 ns GDS build reports 89% instance utilization, filler included (5600 µm² of that is filler). Setup slack at ss/125 °C, 3.0 V is 59.2 ns. Hold slack at ff/−40 °C, 3.6 V is 0.20 ns. Both are met, with no setup or hold violations. Run it at 10 MHz. That slack does not cover a 50 MHz clock.

The eye on the die is decorative Metal4, not a photodiode. An arrow in the same metal points north at the SENSE_A and SENSE_B pins. The light the circuit sees is the pad ESD junction, not a device drawn in the core. Power stripes and routes cut gaps of at least 1 µm through the artwork.

![Metal4 eye](eye_metal4.png)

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
