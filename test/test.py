# SPDX-FileCopyrightText: © 2026 xieliwei
# SPDX-License-Identifier: Apache-2.0

"""cocotb tests for tt_um_eye_spi."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer

CS = 0
SCK = 1
MOSI = 2
SENSE_A = 6
SENSE_B = 7

# 0x03: charge_high at bit6, en_b bit4, en_a bit3, mode[2:0]
CHG = 0x40
EN_B = 0x10
EN_A = 0x08
MODE_A = CHG | EN_B | EN_A | 0
MODE_B = CHG | EN_B | EN_A | 1
MODE_AB = CHG | EN_B | EN_A | 2
MODE_DIFF = CHG | EN_B | EN_A | 3
MODE_INTER = CHG | EN_B | EN_A | 5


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
    ui = _set_bit(ui, CS, 0)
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


def drive_sense(dut, a=None, b=None):
    val = int(dut.uio_in.value)
    if a is not None:
        val = _set_bit(val, SENSE_A, a)
    if b is not None:
        val = _set_bit(val, SENSE_B, b)
    dut.uio_in.value = val


async def program(dut, mode, charge, settle, timeout, rep_trip):
    await spi_write(dut, 0x03, mode)
    await spi_write(dut, 0x04, charge)
    await spi_write(dut, 0x05, settle)
    await spi_write(dut, 0x06, timeout)
    await spi_write(dut, 0x07, rep_trip)


async def wait_done(dut, max_cycles: int = 8000):
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        if (uo >> 2) & 1:
            return
        if not ((uo >> 1) & 1):
            st = await spi_read(dut, 0x08)
            if st & 0x02:
                return
    raise AssertionError("timeout waiting for DONE")


async def oe_high_clocks(dut, bit: int, limit: int = 400):
    """Count clocks a sense OE bit stays high, starting from now."""
    n = 0
    seen = False
    for _ in range(limit):
        await RisingEdge(dut.clk)
        high = (int(dut.uio_oe.value) >> bit) & 1
        if high:
            seen = True
            n += 1
        elif seen:
            return n
    return n if seen else -1


async def busy_high_clocks(dut, limit: int = 20000):
    n = 0
    seen = False
    for _ in range(limit):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        busy = (uo >> 1) & 1
        done = (uo >> 2) & 1
        if busy:
            seen = True
            n += 1
        elif seen and (done or not busy):
            return n
    raise AssertionError("run did not finish")


def start_clock(dut):
    clock = Clock(dut.clk, 100, unit="ns")
    cocotb.start_soon(clock.start())


@cocotb.test()
async def test_reset_defined(dut):
    """Async reset: outputs defined, sense Hi-Z, defaults readable."""
    start_clock(dut)
    await reset_dut(dut)

    assert dut.uo_out.value.is_resolvable
    assert dut.uio_out.value.is_resolvable
    assert dut.uio_oe.value.is_resolvable
    assert int(dut.uio_oe.value) == 0
    assert (int(dut.uo_out.value) & 0x0E) == 0

    assert await spi_read(dut, 0x00) == 0xE1
    assert await spi_read(dut, 0x01) == 0x05
    assert await spi_read(dut, 0x10) == 0x00
    assert await spi_read(dut, 0x02) == 0x00
    assert await spi_read(dut, 0x03) == MODE_A
    assert await spi_read(dut, 0x04) == 8
    assert await spi_read(dut, 0x05) == 2
    assert await spi_read(dut, 0x06) == 64
    assert await spi_read(dut, 0x07) == 0x11
    assert await spi_read(dut, 0x08) == 0x00
    assert await spi_read(dut, 0x0D) == 0xFF
    assert await spi_read(dut, 0x0E) == 0x00


@cocotb.test()
async def test_spi_id_rw(dut):
    """Write/read charge, settle, timeout, mode, trip/repeats."""
    start_clock(dut)
    await reset_dut(dut)

    await spi_write(dut, 0x04, 0x3C)
    await spi_write(dut, 0x05, 0x0A)
    await spi_write(dut, 0x06, 0x40)
    await spi_write(dut, 0x03, MODE_DIFF)
    await spi_write(dut, 0x07, 0x24)  # trip=2, repeats=4
    await spi_write(dut, 0x02, 0x02)  # continuous, no start

    assert await spi_read(dut, 0x04) == 0x3C
    assert await spi_read(dut, 0x05) == 0x0A
    assert await spi_read(dut, 0x06) == 0x40
    assert await spi_read(dut, 0x03) == MODE_DIFF
    assert await spi_read(dut, 0x07) == 0x24
    assert await spi_read(dut, 0x02) == 0x02


async def spi_xfer_mode0(dut, rw: int, addr: int, data: int, half_ns: int) -> int:
    """Mode 0 master, 50% duty. MOSI changes on the falling edge, MISO is sampled on the rising edge."""
    frame = ((rw & 1) << 15) | ((addr & 0x7F) << 8) | (data & 0xFF)
    ui = int(dut.ui_in.value) & ~0x07
    dut.ui_in.value = _set_bit(ui, MOSI, (frame >> 15) & 1)  # CS low, SCK low
    await Timer(half_ns, unit="ns")
    rx = 0
    for i in range(15, -1, -1):
        dut.ui_in.value = _set_bit(int(dut.ui_in.value), SCK, 1)
        if i < 8:
            rx = (rx << 1) | (int(dut.uo_out.value) & 1)
        await Timer(half_ns, unit="ns")
        ui = _set_bit(int(dut.ui_in.value), SCK, 0)
        if i > 0:
            ui = _set_bit(ui, MOSI, (frame >> (i - 1)) & 1)
        dut.ui_in.value = ui
        await Timer(half_ns, unit="ns")
    dut.ui_in.value = _set_bit(int(dut.ui_in.value), CS, 1)
    await Timer(4 * half_ns, unit="ns")
    return rx


@cocotb.test()
async def test_spi_read_at_clk_div_10(dut):
    """A master that samples MISO on the rising edge reads correctly at SCK = clk/10."""
    start_clock(dut)
    await reset_dut(dut)

    for phase_ns in (7, 33, 61, 89):
        await RisingEdge(dut.clk)
        await Timer(phase_ns, unit="ns")
        value = 0xA5 ^ phase_ns
        await spi_xfer_mode0(dut, 1, 0x04, value, 500)
        assert await spi_xfer_mode0(dut, 0, 0x04, 0, 500) == value
        assert await spi_xfer_mode0(dut, 0, 0x00, 0, 500) == 0xE1


@cocotb.test()
async def test_charge_hiz_and_width(dut):
    """OE is high for CHARGE clocks, then Hi-Z. A zero charge acts as 1."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=6, settle=2, timeout=40, rep_trip=0x11)
    mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_A))
    await spi_write(dut, 0x02, 0x01)
    n = await mon
    dut._log.info(f"OE high clocks={n}")
    assert n == 6, f"expected 6 charge clocks, saw {n}"
    assert (int(dut.uio_oe.value) & ((1 << SENSE_A) | (1 << SENSE_B))) == 0

    await wait_done(dut)
    # Pin stayed high, so this one times out at 40.
    assert await spi_read(dut, 0x09) == 40

    await program(dut, MODE_A, charge=0, settle=2, timeout=8, rep_trip=0x11)
    mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_A))
    await spi_write(dut, 0x02, 0x01)
    n0 = await mon
    assert n0 == 1, f"charge 0 should drive one clock, saw {n0}"
    await wait_done(dut)


@cocotb.test()
async def test_settle_changes_runtime(dut):
    """A longer settle holds the pad Hi-Z longer before the count starts."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    async def one(settle):
        await program(dut, MODE_A, charge=2, settle=settle, timeout=5, rep_trip=0x11)
        mon = cocotb.start_soon(busy_high_clocks(dut))
        await spi_write(dut, 0x02, 0x01)
        return await mon

    short = await one(2)
    long = await one(20)
    dut._log.info(f"busy clocks settle2={short} settle20={long}")
    assert 16 <= (long - short) <= 20


@cocotb.test()
async def test_pretrip_and_trip_count(dut):
    """Pin already at the trip level: count is trip_n-1."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=0, b=0)

    await program(dut, MODE_A, charge=2, settle=2, timeout=50, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0B) == 0
    assert (await spi_read(dut, 0x08) & 0x04) == 0

    await program(dut, MODE_A, charge=2, settle=2, timeout=50, rep_trip=0x41)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 3


@cocotb.test()
async def test_timeout_sticky_and_clear(dut):
    """No trip sets the sticky flag; 0x0F bit0 clears it and min/max."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=2, settle=1, timeout=12, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)

    st = await spi_read(dut, 0x08)
    assert st & 0x04, f"timeout sticky expected, STATUS={st:02x}"
    assert (int(dut.uo_out.value) >> 3) & 1
    assert await spi_read(dut, 0x09) == 12
    assert await spi_read(dut, 0x0D) == 12
    assert await spi_read(dut, 0x0E) == 12
    assert st & 0x08  # sticky_valid

    await spi_write(dut, 0x0F, 0x01)
    st = await spi_read(dut, 0x08)
    assert (st & 0x0C) == 0
    assert await spi_read(dut, 0x0D) == 0xFF
    assert await spi_read(dut, 0x0E) == 0x00


@cocotb.test()
async def test_repeats_average_and_clamp(dut):
    """Equal samples average to themselves. repeats=3 is clamped to 4."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=1, settle=1, timeout=10, rep_trip=0x14)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 10

    async def t_rep(code):
        await program(dut, MODE_A, charge=1, settle=1, timeout=10, rep_trip=code)
        mon = cocotb.start_soon(busy_high_clocks(dut))
        await spi_write(dut, 0x02, 0x01)
        return await mon

    t1 = await t_rep(0x11)
    t3 = await t_rep(0x13)  # written 3, clamped to 4
    dut._log.info(f"busy repeats1={t1} repeats3clamped={t3}")
    assert t3 > t1 * 3.5


@cocotb.test()
async def test_differential_and_signed(dut):
    """A already tripped, B times out: RESULT and RESULT_S are A-B."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=0, b=1)

    await program(dut, MODE_DIFF, charge=2, settle=2, timeout=20, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)

    a = await spi_read(dut, 0x09)
    b = await spi_read(dut, 0x0A)
    res = await spi_read(dut, 0x0B)
    res_s = await spi_read(dut, 0x0C)
    dut._log.info(f"A={a} B={b} RESULT={res} RESULT_S={res_s}")
    assert a == 0
    assert b == 20
    assert res == (a - b) & 0xFF
    assert res_s == res
    assert res_s == 0xEC  # -20


@cocotb.test()
async def test_ab_and_interleave(dut):
    """A-then-B and interleave both store A and B. Mode 4 does not measure B."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=0, b=1)

    await program(dut, MODE_AB, charge=2, settle=2, timeout=15, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0A) == 15
    assert await spi_read(dut, 0x0B) == 0  # RESULT is A

    await spi_write(dut, 0x0F, 0x01)
    await program(dut, MODE_INTER, charge=2, settle=2, timeout=15, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0A) == 15

    # Mode 4 measures A only. B's OE stays low and COUNT_B is 0.
    await program(dut, CHG | EN_B | EN_A | 4, charge=4, settle=2, timeout=15, rep_trip=0x11)
    saw_b = False

    async def watch_b():
        nonlocal saw_b
        for _ in range(800):
            await RisingEdge(dut.clk)
            if (int(dut.uio_oe.value) >> SENSE_B) & 1:
                saw_b = True
                return

    mon = cocotb.start_soon(watch_b())
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    await mon
    assert not saw_b
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0A) == 0


@cocotb.test()
async def test_mode_b_and_charge_low(dut):
    """Mode B drives SENSE_B. Charge-low drives the pad low and trips on high."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=0)

    await program(dut, MODE_B, charge=4, settle=2, timeout=30, rep_trip=0x11)
    mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_B))
    await spi_write(dut, 0x02, 0x01)
    # OE monitor is started before the SPI write.
    n = await mon
    assert n == 4
    await wait_done(dut)
    assert await spi_read(dut, 0x0A) == 0
    assert await spi_read(dut, 0x0B) == 0

    # Charge low, pin already high → immediate trip, and the pad is driven low.
    drive_sense(dut, a=1, b=1)
    await program(dut, EN_B | EN_A | 0, charge=5, settle=2, timeout=30, rep_trip=0x11)
    saw_low = False

    async def watch_drive():
        nonlocal saw_low
        for _ in range(400):
            await RisingEdge(dut.clk)
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            if (oe >> SENSE_A) & 1:
                assert ((out >> SENSE_A) & 1) == 0
                saw_low = True
                return

    mon = cocotb.start_soon(watch_drive())
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    await mon
    assert saw_low
    assert await spi_read(dut, 0x09) == 0


@cocotb.test()
async def test_sticky_minmax_signed(dut):
    """Min/max follow the signed difference, then a disabled start leaves them."""
    start_clock(dut)
    await reset_dut(dut)

    # A times out at 10, B already tripped → diff = +10
    drive_sense(dut, a=1, b=0)
    await program(dut, MODE_DIFF, charge=1, settle=1, timeout=10, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x0B) == 10

    # A tripped, B times out → diff = -10
    drive_sense(dut, a=0, b=1)
    await ClockCycles(dut.clk, 4)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x0B) == 0xF6
    assert await spi_read(dut, 0x0D) == 0xF6
    assert await spi_read(dut, 0x0E) == 10

    # No enabled pin: zeros, sticky unchanged.
    await spi_write(dut, 0x03, CHG | 0)  # mode A, both enables off
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0B) == 0
    assert await spi_read(dut, 0x0D) == 0xF6
    assert await spi_read(dut, 0x0E) == 10


@cocotb.test()
async def test_continuous_and_abort(dut):
    """Continuous restarts after DONE. Abort drops OE and stays idle."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    # Long timeout so the second pass is still running when the abort frame lands.
    await program(dut, MODE_A, charge=1, settle=1, timeout=200, rep_trip=0x11)

    saw_done = False
    restarted = False
    await spi_write(dut, 0x02, 0x03)  # start + continuous
    for _ in range(4000):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        busy = (uo >> 1) & 1
        done = (uo >> 2) & 1
        if done and not busy:
            saw_done = True
        elif saw_done and busy:
            restarted = True
            break
    assert saw_done and restarted

    await spi_write(dut, 0x02, 0x04)  # abort, and bit1 clears continuous
    await ClockCycles(dut.clk, 4)
    for _ in range(80):
        await RisingEdge(dut.clk)
        uo = int(dut.uo_out.value)
        assert ((uo >> 1) & 1) == 0
        assert ((uo >> 2) & 1) == 0
    assert int(dut.uio_oe.value) == 0

    # A fresh one-shot can still be aborted before DONE.
    await program(dut, MODE_A, charge=2, settle=1, timeout=200, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await ClockCycles(dut.clk, 10)
    await spi_write(dut, 0x02, 0x04)
    await ClockCycles(dut.clk, 6)
    uo = int(dut.uo_out.value)
    assert ((uo >> 1) & 1) == 0
    assert ((uo >> 2) & 1) == 0
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def test_forced_mid_count(dut):
    """Hold the pin off-trip, then trip: count lands in that window."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=3, settle=2, timeout=80, rep_trip=0x11)

    async def trip_after_charge():
        saw = False
        for _ in range(200):
            await RisingEdge(dut.clk)
            if (int(dut.uio_oe.value) >> SENSE_A) & 1:
                saw = True
            elif saw:
                await ClockCycles(dut.clk, 15)
                drive_sense(dut, a=0)
                return
        raise AssertionError("SENSE_A never driven")

    cocotb.start_soon(trip_after_charge())
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut)
    count = await spi_read(dut, 0x09)
    dut._log.info(f"mid COUNT_A={count}")
    assert 8 <= count <= 40


@cocotb.test()
async def test_prescale_div1_and_div16(dut):
    """/1 keeps charge width. /16 stretches it by 16. The stored count stays in ticks."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=4, settle=1, timeout=6, rep_trip=0x11)
    await spi_write(dut, 0x10, 0x00)
    assert await spi_read(dut, 0x10) == 0
    mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_A, limit=800))
    await spi_write(dut, 0x02, 0x01)
    n1 = await mon
    assert n1 == 4, f"/1 charge should be 4 clocks, saw {n1}"
    await wait_done(dut)
    assert await spi_read(dut, 0x09) == 6

    await spi_write(dut, 0x10, 0x01)
    assert await spi_read(dut, 0x10) == 1
    mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_A, limit=800))
    await spi_write(dut, 0x02, 0x01)
    n16 = await mon
    dut._log.info(f"OE clocks /1={n1} /16={n16}")
    assert n16 == 4 * 16, f"/16 charge should be 64 clocks, saw {n16}"
    await wait_done(dut, max_cycles=20000)
    assert await spi_read(dut, 0x09) == 6


@cocotb.test()
async def test_prescale_256_and_1024(dut):
    """/256 and /1024 set the charge width. The stored timeout stays in ticks."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    async def one(div, oe_limit, busy_limit):
        await spi_write(dut, 0x10, div)
        await program(dut, MODE_A, charge=1, settle=1, timeout=1, rep_trip=0x11)
        oe_mon = cocotb.start_soon(oe_high_clocks(dut, SENSE_A, limit=oe_limit))
        busy_mon = cocotb.start_soon(busy_high_clocks(dut, limit=busy_limit))
        await spi_write(dut, 0x02, 0x01)
        oe_n = await oe_mon
        busy_n = await busy_mon
        count = await spi_read(dut, 0x09)
        return oe_n, busy_n, count

    oe256, busy256, count256 = await one(2, 4000, 20000)
    dut._log.info(f"/256 OE={oe256} busy={busy256} count={count256}")
    assert oe256 == 256, f"/256 charge should be 256 clocks, saw {oe256}"
    assert count256 == 1
    # charge + settle + two measure ticks, all /256, plus the two handshake clocks
    assert 900 <= busy256 <= 1300, f"/256 run should be ~1026 clocks, saw {busy256}"

    oe1024, busy1024, count1024 = await one(3, 8000, 20000)
    dut._log.info(f"/1024 OE={oe1024} busy={busy1024} count={count1024}")
    assert oe1024 == 1024, f"/1024 charge should be 1024 clocks, saw {oe1024}"
    assert count1024 == 1
    assert 3800 <= busy1024 <= 5300, f"/1024 run should be ~4100 clocks, saw {busy1024}"


@cocotb.test()
async def test_prescale_settle_and_timeout(dut):
    """At /16, settle and the decay count stretch by 16 as well as the charge pulse."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)
    await spi_write(dut, 0x10, 0x01)

    async def busy_for(settle, timeout):
        await program(dut, MODE_A, charge=1, settle=settle, timeout=timeout, rep_trip=0x11)
        mon = cocotb.start_soon(busy_high_clocks(dut, limit=20000))
        await spi_write(dut, 0x02, 0x01)
        n = await mon
        assert await spi_read(dut, 0x09) == timeout
        return n

    s2 = await busy_for(2, 4)
    s10 = await busy_for(10, 4)
    t12 = await busy_for(2, 12)
    dut._log.info(f"/16 busy settle2={s2} settle10={s10} timeout12={t12}")
    assert abs((s10 - s2) - 8 * 16) <= 4, f"settle did not scale by 16, delta={s10 - s2}"
    assert abs((t12 - s2) - 8 * 16) <= 4, f"timeout did not scale by 16, delta={t12 - s2}"


@cocotb.test()
async def test_prescale_trip_persistence(dut):
    """Trip persistence counts ticks. A pre-tripped pin at /16 still stores trip_n-1."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=0, b=0)
    await spi_write(dut, 0x10, 0x01)

    await program(dut, MODE_A, charge=2, settle=2, timeout=40, rep_trip=0x41)
    mon = cocotb.start_soon(busy_high_clocks(dut, limit=20000))
    await spi_write(dut, 0x02, 0x01)
    n = await mon
    count = await spi_read(dut, 0x09)
    dut._log.info(f"/16 trip_n=4 count={count} busy={n}")
    assert count == 3
    # 2 charge + 2 settle + 4 measure ticks, times 16, plus handshake
    assert n >= 120, f"trip window was not prescaled, busy={n}"
    assert (await spi_read(dut, 0x08) & 0x04) == 0


@cocotb.test()
async def test_oe_only_while_charging(dut):
    """Mode A drives SENSE_A for CHARGE clocks, then both sense OEs stay low."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=5, settle=3, timeout=8, rep_trip=0x11)
    charge_n = 0
    other_high = False
    oe_after = False

    async def watch():
        nonlocal charge_n, other_high, oe_after
        seen = False
        released = False
        for _ in range(400):
            await RisingEdge(dut.clk)
            oe = int(dut.uio_oe.value)
            out = int(dut.uio_out.value)
            a = (oe >> SENSE_A) & 1
            b = (oe >> SENSE_B) & 1
            if b:
                other_high = True
            if a:
                seen = True
                charge_n += 1
                if ((out >> SENSE_A) & 1) != 1:
                    oe_after = True
            elif seen:
                released = True
                if a or b:
                    oe_after = True
            if released and ((int(dut.uo_out.value) >> 2) & 1):
                return

    mon = cocotb.start_soon(watch())
    await spi_write(dut, 0x02, 0x01)
    await mon
    await wait_done(dut)
    assert charge_n == 5, f"charge OE clocks={charge_n}"
    assert not other_high
    assert not oe_after
    assert int(dut.uio_oe.value) == 0


@cocotb.test()
async def test_count_saturates_at_timeout(dut):
    """TIMEOUT 255 stores 255, including the average of eight full-scale samples."""
    start_clock(dut)
    await reset_dut(dut)
    drive_sense(dut, a=1, b=1)

    await program(dut, MODE_A, charge=1, settle=1, timeout=255, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut, max_cycles=2000)
    assert await spi_read(dut, 0x09) == 255
    assert (await spi_read(dut, 0x08) & 0x04) != 0

    await spi_write(dut, 0x0F, 0x01)
    await program(dut, MODE_A, charge=1, settle=1, timeout=255, rep_trip=0x18)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut, max_cycles=20000)
    assert await spi_read(dut, 0x09) == 255


@cocotb.test()
async def test_diff_clamps(dut):
    """Clamp outside -128..127. +128 and -129 are the wrap edges."""
    start_clock(dut)
    await reset_dut(dut)

    # A times out at 128, B already tripped. Raw subtract is +128, which clamps to +127.
    drive_sense(dut, a=1, b=0)
    await program(dut, MODE_DIFF, charge=1, settle=1, timeout=128, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut, max_cycles=2000)
    assert await spi_read(dut, 0x09) == 128
    assert await spi_read(dut, 0x0A) == 0
    assert await spi_read(dut, 0x0B) == 0x7F
    assert await spi_read(dut, 0x0C) == 0x7F

    # A already tripped, B times out at 129. Raw subtract is -129, which clamps to -128.
    drive_sense(dut, a=0, b=1)
    await program(dut, MODE_DIFF, charge=1, settle=1, timeout=129, rep_trip=0x11)
    await spi_write(dut, 0x02, 0x01)
    await wait_done(dut, max_cycles=2000)
    assert await spi_read(dut, 0x09) == 0
    assert await spi_read(dut, 0x0A) == 129
    assert await spi_read(dut, 0x0B) == 0x80
    assert await spi_read(dut, 0x0C) == 0x80
    assert await spi_read(dut, 0x0D) == 0x80
    assert await spi_read(dut, 0x0E) == 0x7F
