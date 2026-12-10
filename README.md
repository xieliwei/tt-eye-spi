# tt-eye-spi

Tiny Tapeout GF180 **1×1** experimental light coupon: treat bond-pad / ESD diodes as crude photodiodes, measure decay time digitally, configure everything over SPI.

Top module: `tt_um_eye_spi`

**This is experimental.** Board pulls, ESD leakage, epoxy optics, and ambient light all fight you. Expect “cover vs phone LED” demos, not a calibrated lux meter.

## How it works

1. Drive sense pad **high** (or low) for a programmable charge time.
2. Switch the pad to **Hi-Z** (`uio_oe=0`).
3. Wait out settle, then count prescaled ticks until the synced pin trips (or timeout).
4. More photocurrent → faster decay → **smaller** count (with charge-high).

Two pads (`SENSE_A` / `SENSE_B`) support A only, B only, A then B, signed A−B, and an interleaved repeat of A then B. Charge, settle, timeout, trip persistence, and the decay count share one prescaler (`0x10[1:0]`): `0` /1, `1` /16, `2` /256, `3` /1024. Default is /1, so a full-scale 8-bit count is 255 ticks, 25.5 µs at 10 MHz. /16 is 408 µs, /256 is 6.528 ms, /1024 is 26.112 ms. The count stops at TIMEOUT and does not wrap. A reading equal to TIMEOUT means the pin never tripped. SPI stays on `clk`. Repeats are clamped to 1/2/4/8 and averaged by a right shift. Trip count is how many ticks in a row the pin must sit past the threshold.

The fixed-point ratio divider is not in this build. Next to settle, repeats, and min/max it used up the routing margin. A write of mode `4` measures A only and clears COUNT_B. It does not return a ratio.

The eye on the die is decorative Metal4, not a photodiode. The arrow points at the sense pads.

## Pin map

| Pin | Function |
|-----|----------|
| `ui[0]` | SPI `CS_n` |
| `ui[1]` | SPI `SCK` (keep ≤ clk/4) |
| `ui[2]` | SPI `MOSI` |
| `uo[0]` | SPI `MISO` |
| `uo[1]` | `BUSY` |
| `uo[2]` | `DONE` |
| `uo[3]` | `TIMEOUT_STICKY` |
| `uio[6]` | `SENSE_A` (bidir; driven only while charging) |
| `uio[7]` | `SENSE_B` (bidir; driven only while charging) |

SPI framing matches a Mode-0 16-bit register access: `{R/W, addr[6:0], data[7:0]}` with **R/W=1 write**, **R/W=0 read**.

### Why these sense pins?

Charge→Hi-Z needs **bidirectional** pads (`uio_*` + `uio_oe`). Dedicated `ui`/`uo` cannot Hi-Z.

On the demoboard, `uo[0:7]` drive the 7-segment and `ui` often sits on DIP or button paths. `uio[6]` and `uio[7]` stay off those loads. SPI is on `ui[0:2]`, with MISO and status on `uo[0:3]`.

If a pull or neighbour still fights the measurement: **physical-mod fallback** — lift/cut the offending demoboard path or wire the pad to a foil electrode on a quiet net. Document what you cut.

## Register map (summary)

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

Modes: `0` A, `1` B, `2` A then B (RESULT = A), `3` signed A−B, `5` interleave (same A-then-B sequence as mode 2, both enables respected). Mode `4` is reserved and measures A only. A disabled pin is skipped; if the mode has nothing left to measure, the run publishes zeros and does not move min/max.

Every write to CTRL stores CONTINUOUS from bit1, including a start or abort. Abort wins over start in the same byte and releases the pad. Sticky compare is signed in mode 3 and unsigned otherwise — clear it when you change mode. Write the timing registers while idle. Diff-mode RESULT and RESULT_S clamp at -128 and +127. COUNT_A and COUNT_B still hold the magnitudes, so a 200-count gap reads as the rail. On a timeout the count equals the TIMEOUT register.

`clock_hz` in `info.yaml` is 10000000. `src/config.json` sets `CLOCK_PERIOD` to 100 ns. On that build, setup slack at ss/125 °C, 3.0 V is 51.1 ns and hold slack at ff/−40 °C, 3.6 V is 0.15 ns.

## Repo layout

| Path | Role |
|------|------|
| `src/project.v` | Sensor FSM + registers (`tt_um_eye_spi`) |
| `src/spi_slave_rw.v` | SPI Mode 0 R/W slave |
| `info.yaml` | TT metadata / pinout |
| `docs/info.md` | Datasheet stub |
| `test/` | cocotb RTL tests |

Based on [TinyTapeout/ttgf-verilog-template](https://github.com/TinyTapeout/ttgf-verilog-template).

## Run tests

Needs Icarus Verilog + cocotb (WSL/Linux):

```sh
cd test
pip install -r requirements.txt
make -B SIM=icarus
```

## Status

**Implemented:** dual-sense charge→Hi-Z, programmable settle/charge/timeout, trip persistence, 1/2/4/8 repeats with a shift average, modes A / B / A-then-B / clamped signed subtract / interleave, sticky min/max, continuous and abort, per-pin enables, charge polarity, prescaler, async `rst_n`. Counters stay 8-bit so one tile can place.

Left out: the ratio divider (`(A<<4)/B`). Next to the other knobs it didn't leave routing room. Mode 4 reads back, measures A only, and clears COUNT_B.

**TODO:**

- Silicon / demoboard bring-up: confirm quiet pins; foil electrode if pad photocurrent is too weak; physical-mod if pulls win.
- Optional: tune default CHARGE/SETTLE/TIMEOUT after first light.

## License

Apache-2.0 (see `LICENSE`).
