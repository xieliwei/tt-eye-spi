# tt-eye-spi

Tiny Tapeout GF180 **1×1** experimental light coupon: treat bond-pad / ESD diodes as crude photodiodes, measure decay time digitally, configure everything over SPI.

Top module: `tt_um_eye_spi`

**This is experimental.** Board pulls, ESD leakage, epoxy optics, and ambient light all fight you. Expect “cover vs phone LED” demos, not a calibrated lux meter.

## How it works

1. Drive sense pad **high** (or low) for a programmable charge time.
2. Switch the pad to **Hi-Z** (`uio_oe=0`).
3. Count clocks until the CMOS input trips (or timeout).
4. More photocurrent → faster decay → **smaller** count (with charge-high).

Two pads (`SENSE_A` / `SENSE_B`) support A only, B only, A then B, and A−B. Charge and timeout are **8-bit**. Settle is a fixed 2 clocks. Full scale is 255 clocks (25.6 µs at 10 MHz); clock slower if the pad decays slower than that. “Gain” here means those digital timings, not an analog PGA.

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

On the Tiny Tapeout demoboard, `uo[0:7]` drive the 7-segment (heavy loads) and `ui` often sit on DIP/button paths. **`uio[6]` / `uio[7]`** are the quietest bidir pair for a digital-only tile (no 7-seg sink). SPI sits on `ui[0:2]` like `tt-qr-spi`, with MISO/status on `uo[0:3]`.

If a pull or neighbour still fights the measurement: **physical-mod fallback** — lift/cut the offending demoboard path or wire the pad to a foil electrode on a quiet net. Document what you cut.

## Register map (summary)

| Addr | R/W | Name |
|------|-----|------|
| `0x00` | R | ID (`0xE1`) |
| `0x01` | R | VERSION (`0x02`) |
| `0x02` | W | CTRL: bit0 start, bit1 clear timeout sticky |
| `0x03` | R/W | MODE[1:0], CHARGE_HIGH (bit2) |
| `0x04` | R/W | CHARGE cycles (8-bit; `0` means 1) |
| `0x05` | R/W | TIMEOUT cycles (8-bit; `0` means 1) |
| `0x06` | R | STATUS: bit0 busy, bit1 done, bit2 timeout_sticky |
| `0x07` | R | COUNT_A |
| `0x08` | R | COUNT_B |
| `0x09` | R | RESULT |

Modes: `0` A only, `1` B only, `2` A then B (RESULT = A), `3` diff (RESULT = A−B, 8-bit two's complement). Settle is 2 clocks. A zero CHARGE or TIMEOUT is treated as 1.

Write CHARGE, TIMEOUT, and MODE while idle. RESULT in diff mode wraps; read COUNT_A and COUNT_B if you need the full difference.

`clock_hz` in `info.yaml` is **10_000_000** (demoboard docs). Hardening still uses `src/config.json` (`CLOCK_PERIOD` 20 ns).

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

**Implemented:** dual-sense charge→Hi-Z FSM (A, B, A-then-B, A−B), 8-bit charge/timeout, SPI, async `rst_n`, cocotb (reset, SPI R/W, charge→Hi-Z, timeout sticky, differential subtract).

Cut so a 1×1 tile can place: ratio divider, repeat/average, sticky min/max, continuous/abort, per-pin enables, programmable settle and trip count. Counters are 8 bits.

**TODO:**

- Eye GDS die artwork — **phase 2** (digital path first).
- Silicon / demoboard bring-up: confirm quiet pins; foil electrode if pad photocurrent is too weak; physical-mod if pulls win.
- Optional: tune default CHARGE/SETTLE/TIMEOUT after first light.

## License

Apache-2.0 (see `LICENSE`).
