# SPDX-FileCopyrightText: © 2026 xieliwei
# SPDX-License-Identifier: Apache-2.0

"""cocotb tests for tt_um_eye_spi."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

# Pin helpers
CS = 0
SCK = 1
MOSI = 2
SENSE_A = 6
SENSE_B = 7


def _set_bit(val: int, bit: int, level: int) -> int:
    if level:
        return val | (1 << bit)
    return val & ~(1 << bit)


async def reset_dut(dut, hold_cycles: int = 10):
    dut.ena.value = 1
    dut.ui_in.value = 0x01  # CS_n high
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, hold_cycles)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)


async def spi_xfer(dut, rw: int, addr: int, data: int = 0) -> int:
    """16-bit Mode 0 transfer. Returns MISO data byte on reads (rw=0)."""
    frame = ((rw & 1) << 15) | ((addr & 0x7F) << 8) | (data & 0xFF)
    miso_byte = 0

    ui = int(dut.ui_in.value) & ~0x07
    ui = _set_bit(ui, CS, 0)  # assert CS_n
    ui = _set_bit(ui, SCK, 0)
    dut.ui_in.value = ui
    await ClockCycles(dut.clk, 4)

    for i in range(16):
        bit = (frame >> (15 - i)) & 1
        ui = int(dut.ui_in.value)
        ui = _set_bit(ui, MOSI, bit)
        ui = _set_bit(ui, SCK, 0)
        dut.ui_in.value = ui
        await ClockCycles(dut.clk, 2)

        ui = _set_bit(int(dut.ui_in.value), SCK, 1)
        dut.ui_in.value = ui
        await ClockCycles(dut.clk, 2)

        if i >= 8:
            miso_bit = int(dut.uo_out.value) & 1
            miso_byte = ((miso_byte << 1) | miso_bit) & 0xFF

        ui = _set_bit(int(dut.ui_in.value), SCK, 0)
        dut.ui_in.value = ui
        await ClockCycles(dut.clk, 2)

    ui = _set_bit(int(dut.ui_in.value), CS, 1)
    dut.ui_in.value = ui
    await ClockCycles(dut.clk, 4)
    return miso_byte


async def spi_write(dut, addr: int, data: int):
    await spi_xfer(dut, 1, addr, data)


async def spi_read(dut, addr: int) -> int:
    return await spi_xfer(dut, 0, addr, 0)


async def wait_done(dut, max_cycles: int = 5000):
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        if (uo >> 2) & 1:  # DONE
            return
        if not ((uo >> 1) & 1):  # not BUSY and maybe already done
            st = await spi_read(dut, 0x0B)
            if st & 0x02:
                return
    raise AssertionError("timeout waiting for DONE")


def drive_sense(dut, a=None, b=None):
    val = int(dut.uio_in.value)
    if a is not None:
        val = _set_bit(val, SENSE_A, a)
    if b is not None:
        val = _set_bit(val, SENSE_B, b)
    dut.uio_in.value = val


@cocotb.test()
async def test_reset_defined(dut):
    """Async reset: outputs defined, sense Hi-Z, no X."""
    clock = Clock(dut.clk, 100, unit="ns")  # 10 MHz
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    assert dut.uo_out.value.is_resolvable
    assert dut.uio_out.value.is_resolvable
    assert dut.uio_oe.value.is_resolvable
    assert int(dut.uio_oe.value) == 0
    assert (int(dut.uo_out.value) & 0x0E) == 0  # busy/done/sticky clear


@cocotb.test()
async def test_spi_id_rw(dut):
    """SPI read ID/VERSION; write/read back CHARGE."""
    clock = Clock(dut.clk, 100, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    assert await spi_read(dut, 0x00) == 0xE1
    assert await spi_read(dut, 0x01) == 0x01

    await spi_write(dut, 0x04, 0x3C)
    await spi_write(dut, 0x05, 0x01)
    assert await spi_read(dut, 0x04) == 0x3C
    assert await spi_read(dut, 0x05) == 0x01

    # [6]=charge_high, [4]=en_b, [3]=en_a, [2:0]=mode → 0x48
    await spi_write(dut, 0x03, 0x48)
    assert await spi_read(dut, 0x03) == 0x48


@cocotb.test()
async def test_charge_hiz_sequence(dut):
    """Force pin: charge drives OE, then HiZ; trip ends measure with known count."""
    clock = Clock(dut.clk, 100, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    # Hold sense high while measuring so we control trip timing.
    drive_sense(dut, a=1, b=1)

    await spi_write(dut, 0x03, 0x48)  # A only, en_A, charge_high
    await spi_write(dut, 0x04, 5)     # charge
    await spi_write(dut, 0x05, 0)
    await spi_write(dut, 0x06, 2)     # settle
    await spi_write(dut, 0x07, 0)
    await spi_write(dut, 0x08, 200)   # timeout
    await spi_write(dut, 0x09, 0)
    await spi_write(dut, 0x0A, 0x11)  # trip=1, repeats=1

    await spi_write(dut, 0x02, 0x01)  # start

    # Watch for charge OE on A
    saw_oe = False
    for _ in range(40):
        await RisingEdge(dut.clk)
        oe = int(dut.uio_oe.value)
        if oe & (1 << SENSE_A):
            saw_oe = True
            assert (int(dut.uio_out.value) >> SENSE_A) & 1 == 1
            break
    assert saw_oe, "expected SENSE_A OE during charge"

    # Wait until OE clears (HiZ), keep pin high a few cycles, then trip low
    for _ in range(80):
        await RisingEdge(dut.clk)
        if (int(dut.uio_oe.value) & (1 << SENSE_A)) == 0:
            break

    # Stay high through settle into measure, then pull low after ~20 clocks
    drive_sense(dut, a=1)
    await ClockCycles(dut.clk, 20)
    drive_sense(dut, a=0)

    await wait_done(dut)

    count_lo = await spi_read(dut, 0x0C)
    count_hi = await spi_read(dut, 0x0D)
    count = count_lo | (count_hi << 8)
    dut._log.info(f"COUNT_A={count}")
    assert 5 <= count <= 80, f"unexpected count {count}"
    assert (int(dut.uio_oe.value) & ((1 << SENSE_A) | (1 << SENSE_B))) == 0


@cocotb.test()
async def test_timeout_sticky(dut):
    """No trip → timeout sticky set; CLR_STICKY clears it."""
    clock = Clock(dut.clk, 100, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    drive_sense(dut, a=1, b=1)  # never trips (charge_high → need 0)

    await spi_write(dut, 0x03, 0x48)
    await spi_write(dut, 0x04, 2)
    await spi_write(dut, 0x05, 0)
    await spi_write(dut, 0x06, 1)
    await spi_write(dut, 0x07, 0)
    await spi_write(dut, 0x08, 30)
    await spi_write(dut, 0x09, 0)
    await spi_write(dut, 0x0A, 0x11)
    await spi_write(dut, 0x02, 0x01)

    await wait_done(dut, max_cycles=2000)

    st = await spi_read(dut, 0x0B)
    assert st & 0x04, f"timeout sticky expected, STATUS={st:02x}"
    assert (int(dut.uo_out.value) >> 3) & 1

    await spi_write(dut, 0x1C, 0x01)
    st = await spi_read(dut, 0x0B)
    assert (st & 0x04) == 0


@cocotb.test()
async def test_differential_subtract(dut):
    """A and B forced trips at different times → RESULT ≈ A−B."""
    clock = Clock(dut.clk, 100, unit="ns")
    cocotb.start_soon(clock.start())
    await reset_dut(dut)

    drive_sense(dut, a=1, b=1)

    # mode=3 diff_sub, en_a, en_b, charge_high
    await spi_write(dut, 0x03, 0x5B)  # 0b1011011 = chg_h, en_b, en_a, mode3
    await spi_write(dut, 0x04, 3)
    await spi_write(dut, 0x05, 0)
    await spi_write(dut, 0x06, 1)
    await spi_write(dut, 0x07, 0)
    await spi_write(dut, 0x08, 255)
    await spi_write(dut, 0x09, 0)
    await spi_write(dut, 0x0A, 0x11)

    await spi_write(dut, 0x02, 0x01)

    # A measure: after OE releases, wait, trip A early
    phase = "wait_a_meas"
    a_tripped = False
    b_tripped = False
    for _ in range(4000):
        await RisingEdge(dut.clk)
        oe = int(dut.uio_oe.value)
        busy = (int(dut.uo_out.value) >> 1) & 1
        done = (int(dut.uo_out.value) >> 2) & 1

        if phase == "wait_a_meas":
            if (oe & (1 << SENSE_A)) == 0 and busy:
                # allow settle+some measure clocks
                await ClockCycles(dut.clk, 15)
                drive_sense(dut, a=0, b=1)
                a_tripped = True
                phase = "wait_b_charge"
        elif phase == "wait_b_charge":
            if oe & (1 << SENSE_B):
                phase = "wait_b_meas"
                drive_sense(dut, a=0, b=1)
        elif phase == "wait_b_meas":
            if (oe & (1 << SENSE_B)) == 0:
                await ClockCycles(dut.clk, 40)
                drive_sense(dut, a=0, b=0)
                b_tripped = True
                phase = "wait_done"
        elif phase == "wait_done":
            if done:
                break

    assert a_tripped and b_tripped

    await wait_done(dut)
    a = (await spi_read(dut, 0x0C)) | ((await spi_read(dut, 0x0D)) << 8)
    b = (await spi_read(dut, 0x0E)) | ((await spi_read(dut, 0x0F)) << 8)
    res = (await spi_read(dut, 0x10)) | ((await spi_read(dut, 0x11)) << 8)
    # sign-extend 16-bit
    res_s = res if res < 0x8000 else res - 0x10000
    dut._log.info(f"A={a} B={b} RESULT_S={res_s}")
    assert b > a, f"expected B count > A count, A={a} B={b}"
    assert abs(res_s - (a - b)) <= 1
