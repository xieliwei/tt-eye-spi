<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

`tt_um_eye_spi` is a Tiny Tapeout GF180 1×1 design that times how long a charged I/O pad takes to trip after Hi-Z. The current is the pad ESD junction plus board leakage. Clear epoxy lets ambient light and a phone LED reach the pad.

Per enabled sense pin:

1. Drive the pad to the programmed polarity (`CHARGE_HIGH`) for `CHARGE` ticks.
2. Release OE (Hi-Z on that `uio` bit).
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

Configuration and readout are SPI only: Mode 0, 16-bit frames `{R/W, addr[6:0], data[7:0]}`. Status bits also appear on `uo[1:3]`. SCK is sampled by `clk`, and MISO changes 2 to 3 `clk` periods after the falling SCK edge. A write works with SCK up to `clk`/4. A read needs the SCK low time to be longer than 3 `clk` periods plus the board delay, so keep SCK at `clk`/10 or slower: 1 MHz with a 10 MHz clock.

`rst_n` is asynchronous: every register and output is defined after reset (ID/version readable, sense OE off, counters zero, sticky min `0xFF`, sticky max 0). There is no reliance on power-up X.

This is not a lux meter. There is no calibration and no linear current output.

Full scale at 10 MHz is 255 ticks: 25.5 µs at /1, 408 µs at /16, 6.528 ms at /256, 26.112 ms at /1024. At /1, room light usually returns `TIMEOUT`. /256 and /1024 are the settings where the count moves. The logic is static, so a slower `clk` lengthens every window in proportion: at 1 MHz the /1024 full scale is 261 ms.

The sense pins are `uio[6]` and `uio[7]`, so they miss the DIP pulls on `ui` and the 7-segment loads on `uo`. On the chip those two pads are bidirectional cells with a CMOS input (no Schmitt trigger), no pull-up and no pull-down, so with OE low the pad floats.

On the demo board the two nets also go to the board microcontroller (RP2350 GPIO31 and GPIO32 on board v3). The stock firmware sets every pin as an input with the internal pull-down on. That pull-down is tens of kilohms. It discharges the pad within microseconds and gives the same count with the light on or off. After selecting the project, which sets the pins up again, turn off the pull and the input buffer on those two pins. On the RP2350 that is one write per pin to its pad control register: `0x80` to `0x40038080` (GPIO31) and to `0x40038084` (GPIO32), which sets output disable and clears input enable and both pulls. The input buffer matters on the A2 stepping of the RP2350, where an enabled input holds a floating pin near 2.2 V. If the count still does not move with light, cut the track or lift the pin.

The pad has junctions to both rails. Light in the junctions to ground pulls the pad down, and light in the junctions to the supply pulls it up. The junctions to ground also collect carriers from the substrate around them, so charge-high is the setting expected to respond. Try both and keep the one that moves more. The pad has to cross about half the supply inside the window. For a net of C farads that takes C × 1.65 V / 26.112 ms at /1024 and `TIMEOUT` 255, which is 1.6 nA for 25 pF. Less current than that reads `TIMEOUT`.

Counters are 8-bit. A 16-bit datapath plus the ratio divider did not place on one tile.

The die is 346.64 µm by 160.72 µm (one tile). Core area is 51967 µm². In the 100 ns GDS build, cells other than filler cover 46367 µm², 89% of the core. The other 5600 µm² is filler. Setup slack at ss/125 °C, 3.0 V is 59.2 ns. Hold slack at ff/−40 °C, 3.6 V is 0.20 ns. Both are met, with no setup or hold violations. Run it at 10 MHz. That slack does not cover a 50 MHz clock.

The eye on the die is decorative Metal4, not a photodiode. An arrow in the same metal points north at the tile's SENSE_A and SENSE_B pins. The junctions that see light are in the chip's pad ring, at the `uio[6]` and `uio[7]` bond pads (die pads 43 and 44), not in this tile. Power stripes and routes cut gaps of at least 1.5 µm through the artwork, which leaves 8236 µm² of it.

![Metal4 eye](eye_metal4.png)

## How to test

1. Select the project and set the clock to 10 MHz. Release `rst_n` with `CS_n` high; the reset is not synchronised to `clk`.
2. Hook SPI: `CS_n`/`SCK`/`MOSI` on `ui[0:2]`, read `MISO` on `uo[0]`. Keep SCK at 1 MHz or slower.
3. Read ID `0xE1` at addr `0x00`.
4. On the board microcontroller, turn off the pull and the input buffer on the `uio[6]` and `uio[7]` pins. Do this after the project is selected.
5. Write `0x10` = 3 (/1024) and `TIMEOUT` = 255. Program `MODE`, enables, `CHARGE`, `SETTLE`, and trip/repeats; write CTRL bit0 to start. Set bit1 in that same byte for continuous, bit2 to abort.
6. Read the count with the die covered, then with a phone LED on it. Repeat with `CHARGE_HIGH` cleared. Light shortens the decay, so the count drops in the polarity that responds.
7. A count of 0 or 1 in the dark means something on the net is pulling the pad. A count equal to `TIMEOUT` with the LED on means the current is below the window.
8. Compare A vs B in differential mode if one pad is shielded or used as a dark reference.

RTL:

```sh
cd test
pip install -r requirements.txt
make -B SIM=icarus
```

## External hardware

- SPI master (MCU, FTDI, or Raspberry Pi). Keep SCK ≤ clk/10.
- Optional: foil or a board pour tied to `uio[6]` / `uio[7]`.
- Optional: cut a demoboard track that holds the pad.
- No analog `ua` pins. No external HV.
