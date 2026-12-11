# tt-eye-spi

GF180 1×1 light coupon. The sense elements are the bond-pad / ESD diodes. Charge a pad, release it to Hi-Z, count clocks until the input trips, and read the result over SPI.

Top module: `tt_um_eye_spi`

This is not a lux meter. Pulls, ESD leakage, epoxy, and ambient light all change the count. The useful check is cover versus a phone LED.

## How it works

1. Drive the sense pad high or low for `CHARGE` prescaled ticks.
2. Set `uio_oe` to 0 (Hi-Z).
3. Wait `SETTLE` ticks, then count until the synced pin has sat past the trip level for `TRIP_N` ticks, or until `TIMEOUT`.
4. With charge-high, more photocurrent decays the pad faster and the count is smaller.

`SENSE_A` / `SENSE_B` can run as A only, B only, A then B, signed A−B, or an interleaved A-then-B. Charge, settle, timeout, trip persistence, and the decay count share one prescaler (`0x10[1:0]`): `0` /1, `1` /16, `2` /256, `3` /1024. Default is /1, so a full-scale 8-bit count is 255 ticks, 25.5 µs at 10 MHz. /16 is 408 µs, /256 is 6.528 ms, /1024 is 26.112 ms. The count stops at TIMEOUT and does not wrap. A reading equal to TIMEOUT means the pin never tripped. SPI stays on `clk`. Repeats are clamped to 1/2/4/8 and averaged by a right shift. Trip count is how many ticks in a row the pin must sit past the threshold.

The datapath is 8-bit so the design places on one tile. The fixed-point ratio divider is not in this build. Next to settle, repeats, and min/max it used up the routing margin. A write of mode `4` measures A only and clears COUNT_B. It does not return a ratio.

The eye on the die is decorative Metal4, not a photodiode. The arrow points at the sense pads.

## Pin map

| Pin | Function |
|-----|----------|
| `ui[0]` | SPI `CS_n` |
| `ui[1]` | SPI `SCK` (keep ≤ clk/10) |
| `ui[2]` | SPI `MOSI` |
| `uo[0]` | SPI `MISO` |
| `uo[1]` | `BUSY` |
| `uo[2]` | `DONE` |
| `uo[3]` | `TIMEOUT_STICKY` |
| `uio[6]` | `SENSE_A` (bidir; driven only while charging) |
| `uio[7]` | `SENSE_B` (bidir; driven only while charging) |

SPI framing is Mode 0, 16 bits: `{R/W, addr[6:0], data[7:0]}`, with R/W=1 for write and R/W=0 for read. MISO changes 2 to 3 `clk` periods after the falling SCK edge, so a read needs SCK at `clk`/10 or slower (1 MHz at 10 MHz). A write works up to `clk`/4.

Charge then Hi-Z needs a bidirectional pad (`uio_*` and `uio_oe`). `ui` and `uo` cannot Hi-Z. On the demoboard, `uo[0:7]` drive the 7-segment and `ui` is often on a DIP or a button, so the sense pins are `uio[6]` and `uio[7]`. SPI is `ui[0:2]`. MISO and status are `uo[0:3]`.

If a pull or a neighbour net holds the pad, lift or cut that path, or wire the pad to a foil electrode on a net nothing else drives.

## Register map

| Addr | R/W | Name |
|------|-----|------|
| `0x00` | R | ID (`0xE1`) |
| `0x01` | R | VERSION (`0x05`) |
| `0x02` | R/W | CTRL write: bit0 start, bit1 continuous, bit2 abort. Readback is bit1 only |
| `0x03` | R/W | MODE[2:0], EN_A (bit3), EN_B (bit4), CHARGE_HIGH (bit6) |
| `0x04` | R/W | CHARGE cycles (`0` means 1) |
| `0x05` | R/W | SETTLE cycles (`0` means 1; use ≥ 2) |
| `0x06` | R/W | TIMEOUT cycles (`0` means 1) |
| `0x07` | R/W | REPEATS[3:0], TRIP_N[7:4] (`0` means 1). Repeats used as 1, 2, 4, or 8 |
| `0x08` | R | STATUS: bit0 busy, bit1 done, bit2 timeout_sticky, bit3 sticky_valid |
| `0x09` | R | COUNT_A (shift-average) |
| `0x0A` | R | COUNT_B (shift-average) |
| `0x0B` | R | RESULT, captured when DONE rises |
| `0x0C` | R | RESULT_S, signed COUNT_A − COUNT_B, clamped to -128..+127 |
| `0x0D` | R | STICKY_MIN |
| `0x0E` | R | STICKY_MAX |
| `0x0F` | W | bit0 clears timeout sticky and min/max |
| `0x10` | R/W | PRE[1:0]. `0` /1, `1` /16, `2` /256, `3` /1024. Reset is /1 |

Modes: `0` A, `1` B, `2` A then B (RESULT = A), `3` signed A−B, `5` interleave (same A-then-B sequence as mode 2, both enables respected). Mode `4` is reserved and measures A only. A disabled pin is skipped; if the mode has nothing left to measure, the run writes zeros and does not move min/max.

Every write to CTRL stores CONTINUOUS from bit1, including a start or abort. Abort wins over start in the same byte and releases the pad. Sticky compare is signed in mode 3 and unsigned otherwise. Clear it when you change mode. Write the timing registers while idle. Diff-mode RESULT and RESULT_S clamp at -128 and +127. COUNT_A and COUNT_B still hold the magnitudes, so a 200-count gap reads as the rail. On a timeout the count equals the TIMEOUT register.

`clock_hz` in `info.yaml` is 10000000. `src/config.json` sets `CLOCK_PERIOD` to 100 ns. On that build, setup slack at ss/125 °C, 3.0 V is 59.2 ns and hold slack at ff/−40 °C, 3.6 V is 0.20 ns.

## Repo layout

| Path | Role |
|------|------|
| `src/project.v` | Sensor FSM + registers (`tt_um_eye_spi`) |
| `src/spi_slave_rw.v` | SPI Mode 0 R/W slave |
| `info.yaml` | TT metadata / pinout |
| `docs/info.md` | Datasheet source |
| `docs/datasheet.pdf` | Datasheet PDF |
| `test/` | cocotb RTL tests |

Based on [TinyTapeout/ttgf-verilog-template](https://github.com/TinyTapeout/ttgf-verilog-template).

## Run tests

Needs Icarus Verilog + cocotb (WSL/Linux):

```sh
cd test
pip install -r requirements.txt
make -B SIM=icarus
```

## Bring-up

- The demo board microcontroller is on the `uio[6]` and `uio[7]` nets (RP2350 GPIO31 and GPIO32 on board v3), and its stock firmware turns the pull-down on. Turn off the pull and the input buffer on those two pins: write `0x80` to `0x40038080` and `0x40038084`. Lift or cut the net if the pad is still held.
- Start at `0x10` = 3 and `TIMEOUT` = 255, and try both `CHARGE_HIGH` settings. The reset values (/1, `TIMEOUT` 64) cover 6.4 µs, which is too short for light.

## License

Apache-2.0 (see `LICENSE`).
