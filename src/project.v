/*
 * Copyright (c) 2026 xieliwei
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny Tapeout GF180 1x1: experimental pad/ESD photocurrent light sensor.
 * Charge → Hi-Z → count clocks until the CMOS input trips (or timeout).
 * Dual sense pins. Differential mode is A − B. SPI config.
 *
 * Fit on one tile: 8-bit charge/timeout, fixed 2-clock settle.
 * No repeats, ratio divider, or min/max trackers.
 *
 * Pin map:
 *   ui[0]=CS_n  ui[1]=SCK  ui[2]=MOSI
 *   uo[0]=MISO  uo[1]=BUSY  uo[2]=DONE  uo[3]=TIMEOUT_STICKY
 *   uio[6]=SENSE_A  uio[7]=SENSE_B  (bidir; driven only while charging)
 *
 * “Gain” here is charge/timeout (and which pin) — not an analog PGA.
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
  localparam [7:0] REG_VERSION = 8'h02;

  localparam [1:0] MODE_A    = 2'd0;
  localparam [1:0] MODE_B    = 2'd1;
  localparam [1:0] MODE_AB   = 2'd2;
  localparam [1:0] MODE_DIFF = 2'd3;

  localparam [2:0] ST_IDLE    = 3'd0;
  localparam [2:0] ST_CHARGE  = 3'd1;
  localparam [2:0] ST_SETTLE  = 3'd2;
  localparam [2:0] ST_MEASURE = 3'd3;
  localparam [2:0] ST_NEXT    = 3'd4;
  localparam [2:0] ST_FINISH  = 3'd5;

  // Two clocks of Hi-Z before counting, so the pad driver is off.
  localparam [7:0] SETTLE_N = 8'd2;

  reg        cfg_charge_high;
  reg  [1:0] cfg_mode;
  reg  [7:0] cfg_charge;
  reg  [7:0] cfg_timeout;

  reg        busy;
  reg        done;
  reg        timeout_sticky;
  reg  [7:0] count_a;
  reg  [7:0] count_b;

  reg sense_oe_a, sense_oe_b;

  // OUT may stay at the charge level; OE low is what makes the pad Hi-Z.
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

  // DIFF is an 8-bit two's-complement wrap of A − B. Other modes echo a count.
  wire [7:0] result =
      (cfg_mode == MODE_B)    ? count_b :
      (cfg_mode == MODE_DIFF) ? (count_a - count_b) :
                                count_a;

  always @(*) begin
    case (spi_addr)
      7'h00: spi_rd_data = REG_ID;
      7'h01: spi_rd_data = REG_VERSION;
      7'h03: spi_rd_data = {5'b0, cfg_charge_high, cfg_mode};
      7'h04: spi_rd_data = cfg_charge;
      7'h05: spi_rd_data = cfg_timeout;
      7'h06: spi_rd_data = {5'b0, timeout_sticky, done, busy};
      7'h07: spi_rd_data = count_a;
      7'h08: spi_rd_data = count_b;
      7'h09: spi_rd_data = result;
      default: spi_rd_data = 8'h00;
    endcase
  end

  reg [2:0] state;
  reg [7:0] cnt;
  reg       active_is_b;

  wire do_start = spi_wr_stb && (spi_addr == 7'h02) && spi_wr_data[0];
  wire do_clr   = spi_wr_stb && (spi_addr == 7'h02) && spi_wr_data[1];

  wire [7:0] charge_n  = (cfg_charge  == 8'd0) ? 8'd1 : cfg_charge;
  wire [7:0] timeout_n = (cfg_timeout == 8'd0) ? 8'd1 : cfg_timeout;
  wire       trip_level = cfg_charge_high ? 1'b0 : 1'b1;
  wire       trip = active_is_b ? (pin_b == trip_level) : (pin_a == trip_level);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      cfg_charge_high <= 1'b1;
      cfg_mode        <= MODE_A;
      cfg_charge      <= 8'd8;
      cfg_timeout     <= 8'd64;

      busy            <= 1'b0;
      done            <= 1'b0;
      timeout_sticky  <= 1'b0;
      count_a         <= 8'd0;
      count_b         <= 8'd0;

      sense_oe_a      <= 1'b0;
      sense_oe_b      <= 1'b0;

      state           <= ST_IDLE;
      cnt             <= 8'd0;
      active_is_b     <= 1'b0;
    end else begin
      if (spi_wr_stb) begin
        case (spi_addr)
          7'h03: begin
            cfg_mode        <= spi_wr_data[1:0];
            cfg_charge_high <= spi_wr_data[2];
          end
          7'h04: cfg_charge  <= spi_wr_data;
          7'h05: cfg_timeout <= spi_wr_data;
          default: ;
        endcase
      end

      case (state)
        ST_IDLE: begin
          busy       <= 1'b0;
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (do_start) begin
            done        <= 1'b0;
            busy        <= 1'b1;
            count_a     <= 8'd0;
            count_b     <= 8'd0;
            active_is_b <= (cfg_mode == MODE_B);
            cnt         <= charge_n;
            state       <= ST_CHARGE;
          end
        end

        ST_CHARGE: begin
          sense_oe_a <= !active_is_b;
          sense_oe_b <= active_is_b;
          if (cnt <= 8'd1) begin
            cnt   <= SETTLE_N;
            state <= ST_SETTLE;
          end else begin
            cnt <= cnt - 8'd1;
          end
        end

        ST_SETTLE: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (cnt <= 8'd1) begin
            cnt   <= 8'd0;
            state <= ST_MEASURE;
          end else begin
            cnt <= cnt - 8'd1;
          end
        end

        ST_MEASURE: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (trip || (cnt >= timeout_n)) begin
            if (!trip)
              timeout_sticky <= 1'b1;
            if (!active_is_b)
              count_a <= cnt;
            else
              count_b <= cnt;
            state <= ST_NEXT;
          end else begin
            cnt <= cnt + 8'd1;
          end
        end

        ST_NEXT: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (!active_is_b && (cfg_mode == MODE_AB || cfg_mode == MODE_DIFF)) begin
            active_is_b <= 1'b1;
            cnt         <= charge_n;
            state       <= ST_CHARGE;
          end else begin
            state <= ST_FINISH;
          end
        end

        ST_FINISH: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          done  <= 1'b1;
          busy  <= 1'b0;
          state <= ST_IDLE;
        end

        default: begin
          state      <= ST_IDLE;
          busy       <= 1'b0;
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
        end
      endcase

      // Explicit clear wins over a timeout in the same cycle.
      if (do_clr)
        timeout_sticky <= 1'b0;
    end
  end

  wire _unused = &{ena, ui_in[7:3], uio_in[5:0], 1'b0};

endmodule
