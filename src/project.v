/*
 * Copyright (c) 2026 xieliwei
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny Tapeout GF180 1x1: experimental pad/ESD photocurrent light sensor.
 * Charge → Hi-Z → count clocks until the CMOS input trips (or timeout).
 * Dual sense pins. SPI config.
 *
 * Datapath is 8-bit on purpose. The 16-bit counters and 32-bit ratio
 * divider came out at ~158% and would not place on one tile.
 *
 * Pin map:
 *   ui[0]=CS_n  ui[1]=SCK  ui[2]=MOSI
 *   uo[0]=MISO  uo[1]=BUSY  uo[2]=DONE  uo[3]=TIMEOUT_STICKY
 *   uio[6]=SENSE_A  uio[7]=SENSE_B  (bidir; driven only while charging)
 *
 * “Gain” is charge / settle / timeout / trip persistence / repeats /
 * polarity / which pin. Not an analog PGA.
 *
 * Registers (all 8-bit):
 *   0x00 R  ID 0xE1
 *   0x01 R  VERSION 0x05
 *   0x02 RW CTRL  W: bit0 start, bit1 continuous, bit2 abort
 *                 R: bit1 continuous (start/abort are pulses)
 *   0x03 RW mode[2:0], EN_A bit3, EN_B bit4, CHARGE_HIGH bit6
 *   0x04 RW CHARGE   (0 means 1)
 *   0x05 RW SETTLE   (0 means 1; use >= 2 with the 2-flop sync)
 *   0x06 RW TIMEOUT  (0 means 1)
 *   0x07 RW repeats[3:0] (used as 1/2/4/8), trip_n[7:4] (0 means 1)
 *   0x10 RW PRE[1:0]  0=/1, 1=/16, 2=/256, 3=/1024. Default /1.
 *                 Scales charge, settle, timeout, trip persistence,
 *                 and the decay count. SPI stays on clk.
 *   0x08 R  STATUS busy, done, timeout_sticky, sticky_valid
 *   0x09 R  COUNT_A  shift-average of the A samples
 *   0x0A R  COUNT_B
 *   0x0B R  RESULT   captured when DONE rises
 *   0x0C R  RESULT_S signed COUNT_A - COUNT_B
 *   0x0D R  STICKY_MIN
 *   0x0E R  STICKY_MAX
 *   0x0F W  bit0 clears timeout sticky and min/max
 *
 * Modes: 0 A, 1 B, 2 A then B, 3 signed A-B, 5 interleave.
 * Mode 4 (fixed-point ratio) is not in this build — the divider did not
 * fit beside settle/repeats/min-max with routing room left. A write of
 * mode 4 behaves as A-only. Interleave uses the same A-then-B repeat
 * sequence as mode 2 (both enables respected).
 * Sticky compare is signed in mode 3, unsigned otherwise.
 * The decay count stops at TIMEOUT (1..255) and does not wrap.
 * Signed A-B clamps at -128 and +127. A wider gap reads as that rail,
 * so 0-200 is -128 rather than a wrapped +56.
 * A CTRL write stores CONTINUOUS from bit1 even when also starting.
 */

`default_nettype none

module tt_um_eye_spi (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  wire spi_cs_n = ui_in[0];
  wire spi_sck  = ui_in[1];
  wire spi_mosi = ui_in[2];
  wire spi_miso;

  localparam SENSE_A = 6;
  localparam SENSE_B = 7;

  localparam [7:0] REG_ID      = 8'hE1;
  localparam [7:0] REG_VERSION = 8'h05;

  localparam [2:0] MODE_A     = 3'd0;
  localparam [2:0] MODE_B     = 3'd1;
  localparam [2:0] MODE_AB    = 3'd2;
  localparam [2:0] MODE_DIFF  = 3'd3;
  localparam [2:0] MODE_INTER = 3'd5;

  localparam [2:0] ST_IDLE    = 3'd0;
  localparam [2:0] ST_CHARGE  = 3'd1;
  localparam [2:0] ST_SETTLE  = 3'd2;
  localparam [2:0] ST_MEASURE = 3'd3;
  localparam [2:0] ST_NEXT    = 3'd4;
  localparam [2:0] ST_FINISH  = 3'd5;

  reg        cfg_cont;
  reg  [2:0] cfg_mode;
  reg        cfg_charge_high;
  reg        cfg_en_a;
  reg        cfg_en_b;
  reg  [3:0] cfg_trip_n;
  reg  [3:0] cfg_repeats;
  reg  [7:0] cfg_charge;
  reg  [7:0] cfg_settle;
  reg  [7:0] cfg_timeout;
  reg  [1:0] cfg_div;
  reg  [9:0] psc;

  reg        busy;
  reg        done;
  reg        timeout_sticky;
  reg  [7:0] count_a;
  reg  [7:0] count_b;
  reg  [7:0] result_q;
  reg  [7:0] sticky_min;
  reg  [7:0] sticky_max;
  reg        sticky_valid;

  reg        sense_oe_a, sense_oe_b;

  // OUT holds the charge level; OE low is what makes the pad Hi-Z.
  assign uio_out = {cfg_charge_high, cfg_charge_high, 6'b0};
  assign uio_oe  = {sense_oe_b, sense_oe_a, 6'b0};
  assign uo_out  = {4'b0, timeout_sticky, done, busy, spi_miso};

  reg [1:0] pin_a_s, pin_b_s;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pin_a_s <= 2'b00;
      pin_b_s <= 2'b00;
    end else begin
      pin_a_s <= {pin_a_s[0], uio_in[SENSE_A]};
      pin_b_s <= {pin_b_s[0], uio_in[SENSE_B]};
    end
  end
  wire pin_a = pin_a_s[1];
  wire pin_b = pin_b_s[1];

  wire       spi_wr_stb;
  wire [6:0] spi_addr;
  wire [7:0] spi_wr_data;
  reg  [7:0] spi_rd_data;

  spi_slave_rw u_spi (
      .clk(clk), .rst_n(rst_n),
      .cs_n(spi_cs_n), .sck(spi_sck), .mosi(spi_mosi), .miso(spi_miso),
      .rd_data(spi_rd_data), .wr_stb(spi_wr_stb), .addr(spi_addr), .wr_data(spi_wr_data)
  );

  // 9-bit subtract, then clamp. An 8-bit subtract turns 0-200 into +56.
  function [7:0] sat_diff(input [7:0] a, input [7:0] b);
    reg [8:0] d;
    begin
      d = {1'b0, a} - {1'b0, b};
      if (!d[8] && d[7])
        sat_diff = 8'h7F;
      else if (d[8] && (d < 9'd384))
        sat_diff = 8'h80;
      else
        sat_diff = d[7:0];
    end
  endfunction

  wire [7:0] result_s = sat_diff(count_a, count_b);

  always @(*) begin
    case (spi_addr)
      7'h00: spi_rd_data = REG_ID;
      7'h01: spi_rd_data = REG_VERSION;
      7'h02: spi_rd_data = {6'b0, cfg_cont, 1'b0};
      7'h03: spi_rd_data = {1'b0, cfg_charge_high, 1'b0, cfg_en_b, cfg_en_a, cfg_mode};
      7'h04: spi_rd_data = cfg_charge;
      7'h05: spi_rd_data = cfg_settle;
      7'h06: spi_rd_data = cfg_timeout;
      7'h07: spi_rd_data = {cfg_trip_n, cfg_repeats};
      7'h08: spi_rd_data = {4'b0, sticky_valid, timeout_sticky, done, busy};
      7'h10: spi_rd_data = {6'b0, cfg_div};
      7'h09: spi_rd_data = count_a;
      7'h0A: spi_rd_data = count_b;
      7'h0B: spi_rd_data = result_q;
      7'h0C: spi_rd_data = result_s;
      7'h0D: spi_rd_data = sticky_min;
      7'h0E: spi_rd_data = sticky_max;
      default: spi_rd_data = 8'h00;
    endcase
  end

  reg [2:0] state;
  reg [7:0] cnt;
  reg [3:0] trip_cnt;
  reg       active_is_b;
  reg [3:0] rep_idx;
  reg [3:0] reps_n;
  reg [1:0] reps_shift;
  reg [10:0] sum_a;
  reg [10:0] sum_b;

  wire mode_b_only = (cfg_mode == MODE_B);
  wire mode_pair   = (cfg_mode == MODE_AB) || (cfg_mode == MODE_DIFF) ||
                     (cfg_mode == MODE_INTER);
  wire want_a = !mode_b_only && cfg_en_a;
  wire want_b = mode_b_only ? cfg_en_b : (mode_pair && cfg_en_b);

  wire [7:0] charge_n  = (cfg_charge  == 8'd0) ? 8'd1 : cfg_charge;
  wire [7:0] settle_n  = (cfg_settle  == 8'd0) ? 8'd1 : cfg_settle;
  wire [7:0] timeout_n = (cfg_timeout == 8'd0) ? 8'd1 : cfg_timeout;
  wire [3:0] trip_need = (cfg_trip_n == 4'd0) ? 4'd1 : cfg_trip_n;
  wire       trip_level = cfg_charge_high ? 1'b0 : 1'b1;
  wire       trip_raw = active_is_b ? (pin_b == trip_level) : (pin_a == trip_level);
  wire [3:0] trip_cnt_inc = trip_cnt + 4'd1;
  wire       tripped = trip_raw && (trip_cnt_inc >= trip_need);

  // 8 samples of 255 sum to 2040. The /1,/2,/4,/8 shift still fits in 8 bits.
  wire [7:0] fin_a = sum_a >> reps_shift;
  wire [7:0] fin_b = sum_b >> reps_shift;
  wire [7:0] fin_diff = sat_diff(fin_a, fin_b);
  wire [7:0]  fin_result =
      (cfg_mode == MODE_B)    ? fin_b :
      (cfg_mode == MODE_DIFF) ? fin_diff :
                                fin_a;

  // 0=/1, 1=/16, 2=/256, 3=/1024. Terminal count is divisor-1.
  wire [9:0] div_m1 =
      (cfg_div == 2'd1) ? 10'd15 :
      (cfg_div == 2'd2) ? 10'd255 :
      (cfg_div == 2'd3) ? 10'd1023 :
                          10'd0;
  wire meas_tick = (psc >= div_m1);

  wire do_start = spi_wr_stb && (spi_addr == 7'h02) && spi_wr_data[0];
  wire do_abort = spi_wr_stb && (spi_addr == 7'h02) && spi_wr_data[2];
  wire do_clr   = spi_wr_stb && (spi_addr == 7'h0F) && spi_wr_data[0];
  wire go = !do_abort && (do_start || (cfg_cont && done)) && (want_a || want_b);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      cfg_cont        <= 1'b0;
      cfg_mode        <= MODE_A;
      cfg_charge_high <= 1'b1;
      cfg_en_a        <= 1'b1;
      cfg_en_b        <= 1'b1;
      cfg_trip_n      <= 4'd1;
      cfg_repeats     <= 4'd1;
      cfg_charge      <= 8'd8;
      cfg_settle      <= 8'd2;
      cfg_timeout     <= 8'd64;
      cfg_div         <= 2'd0;
      psc             <= 10'd0;

      busy            <= 1'b0;
      done            <= 1'b0;
      timeout_sticky  <= 1'b0;
      count_a         <= 8'd0;
      count_b         <= 8'd0;
      result_q        <= 8'd0;
      sticky_min      <= 8'hFF;
      sticky_max      <= 8'd0;
      sticky_valid    <= 1'b0;

      sense_oe_a      <= 1'b0;
      sense_oe_b      <= 1'b0;

      state           <= ST_IDLE;
      cnt             <= 8'd0;
      trip_cnt        <= 4'd0;
      active_is_b     <= 1'b0;
      rep_idx         <= 4'd0;
      reps_n          <= 4'd1;
      reps_shift      <= 2'd0;
      sum_a           <= 11'd0;
      sum_b           <= 11'd0;
    end else begin
      sense_oe_a <= 1'b0;
      sense_oe_b <= 1'b0;

      if (spi_wr_stb) begin
        case (spi_addr)
          7'h02: cfg_cont <= spi_wr_data[1];
          7'h03: begin
            cfg_mode        <= spi_wr_data[2:0];
            cfg_en_a        <= spi_wr_data[3];
            cfg_en_b        <= spi_wr_data[4];
            cfg_charge_high <= spi_wr_data[6];
          end
          7'h04: cfg_charge  <= spi_wr_data;
          7'h05: cfg_settle  <= spi_wr_data;
          7'h06: cfg_timeout <= spi_wr_data;
          7'h07: begin
            cfg_repeats <= spi_wr_data[3:0];
            cfg_trip_n  <= spi_wr_data[7:4];
          end
          7'h10: cfg_div <= spi_wr_data[1:0];
          default: ;
        endcase
      end

      if (do_abort && (state != ST_IDLE)) begin
        busy  <= 1'b0;
        state <= ST_IDLE;
      end else begin
        case (state)
          ST_IDLE: begin
            if (go) begin
              done        <= 1'b0;
              busy        <= 1'b1;
              rep_idx     <= 4'd0;
              sum_a       <= 11'd0;
              sum_b       <= 11'd0;
              active_is_b <= !want_a;
              cnt         <= charge_n;
              psc         <= 10'd0;
              state       <= ST_CHARGE;
              if (cfg_repeats <= 4'd1) begin
                reps_n     <= 4'd1;
                reps_shift <= 2'd0;
              end else if (cfg_repeats <= 4'd2) begin
                reps_n     <= 4'd2;
                reps_shift <= 2'd1;
              end else if (cfg_repeats <= 4'd4) begin
                reps_n     <= 4'd4;
                reps_shift <= 2'd2;
              end else begin
                reps_n     <= 4'd8;
                reps_shift <= 2'd3;
              end
            end else if (do_start && !want_a && !want_b) begin
              // Enabled pins don't cover this mode: publish zeros and stop.
              count_a  <= 8'd0;
              count_b  <= 8'd0;
              result_q <= 8'd0;
              done     <= 1'b1;
              busy     <= 1'b0;
            end else begin
              busy <= 1'b0;
            end
          end

          ST_CHARGE: begin
            sense_oe_a <= !active_is_b;
            sense_oe_b <= active_is_b;
            if (meas_tick) begin
              psc <= 10'd0;
              if (cnt <= 8'd1) begin
                cnt   <= settle_n;
                state <= ST_SETTLE;
              end else begin
                cnt <= cnt - 8'd1;
              end
            end else begin
              psc <= psc + 10'd1;
            end
          end

          ST_SETTLE: begin
            trip_cnt <= 4'd0;
            if (meas_tick) begin
              psc <= 10'd0;
              if (cnt <= 8'd1) begin
                cnt   <= 8'd0;
                state <= ST_MEASURE;
              end else begin
                cnt <= cnt - 8'd1;
              end
            end else begin
              psc <= psc + 10'd1;
            end
          end

          ST_MEASURE: begin
            if (meas_tick) begin
              psc <= 10'd0;
              if (tripped || (cnt >= timeout_n)) begin
                if (!tripped)
                  timeout_sticky <= 1'b1;
                if (!active_is_b)
                  sum_a <= sum_a + {3'b0, cnt};
                else
                  sum_b <= sum_b + {3'b0, cnt};
                state <= ST_NEXT;
              end else begin
                // timeout_n is 1..255, so this add never rolls the counter over.
                cnt <= cnt + 8'd1;
                if (trip_raw)
                  trip_cnt <= trip_cnt_inc;
                else
                  trip_cnt <= 4'd0;
              end
            end else begin
              psc <= psc + 10'd1;
            end
          end

          ST_NEXT: begin
            if (!active_is_b && want_b) begin
              active_is_b <= 1'b1;
              cnt         <= charge_n;
              psc         <= 10'd0;
              state       <= ST_CHARGE;
            end else if ((rep_idx + 4'd1) < reps_n) begin
              rep_idx     <= rep_idx + 4'd1;
              active_is_b <= !want_a;
              cnt         <= charge_n;
              psc         <= 10'd0;
              state       <= ST_CHARGE;
            end else begin
              state <= ST_FINISH;
            end
          end

          ST_FINISH: begin
            count_a  <= fin_a;
            count_b  <= fin_b;
            result_q <= fin_result;
            if (!sticky_valid) begin
              sticky_min   <= fin_result;
              sticky_max   <= fin_result;
              sticky_valid <= 1'b1;
            end else if (cfg_mode == MODE_DIFF) begin
              if ($signed(fin_result) < $signed(sticky_min))
                sticky_min <= fin_result;
              if ($signed(fin_result) > $signed(sticky_max))
                sticky_max <= fin_result;
            end else begin
              if (fin_result < sticky_min) sticky_min <= fin_result;
              if (fin_result > sticky_max) sticky_max <= fin_result;
            end
            done  <= 1'b1;
            busy  <= 1'b0;
            state <= ST_IDLE;
          end

          default: begin
            busy  <= 1'b0;
            state <= ST_IDLE;
          end
        endcase
      end

      // Clear wins over a timeout latched in this same cycle.
      if (do_clr) begin
        timeout_sticky <= 1'b0;
        sticky_min     <= 8'hFF;
        sticky_max     <= 8'd0;
        sticky_valid   <= 1'b0;
      end
    end
  end

  wire _unused = &{ena, ui_in[7:3], uio_in[5:0], 1'b0};

endmodule
