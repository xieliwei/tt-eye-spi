/*
 * Copyright (c) 2026 xieliwei
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tiny Tapeout GF180 1x1: experimental pad/ESD photocurrent light sensor.
 * Charge → Hi-Z → count clocks until CMOS input trips (or timeout).
 * Dual sense pins for differential / dark-reference. SPI-configurable.
 *
 * Pin map:
 *   ui[0]=CS_n  ui[1]=SCK  ui[2]=MOSI
 *   uo[0]=MISO  uo[1]=BUSY  uo[2]=DONE  uo[3]=TIMEOUT_STICKY
 *   uio[6]=SENSE_A  uio[7]=SENSE_B  (bidir; driven only while charging)
 *
 * “Gain” here is digital timing/threshold/repeats — not an analog PGA.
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
  localparam [7:0] REG_VERSION = 8'h01;

  localparam [2:0] MODE_A          = 3'd0;
  localparam [2:0] MODE_B          = 3'd1;
  localparam [2:0] MODE_A_THEN_B   = 3'd2;
  localparam [2:0] MODE_DIFF_SUB   = 3'd3;
  localparam [2:0] MODE_DIFF_RATIO = 3'd4;
  localparam [2:0] MODE_INTERLEAVE = 3'd5;

  localparam [2:0] ST_IDLE    = 3'd0;
  localparam [2:0] ST_CHARGE  = 3'd1;
  localparam [2:0] ST_SETTLE  = 3'd2;
  localparam [2:0] ST_MEASURE = 3'd3;
  localparam [2:0] ST_NEXT    = 3'd4;
  localparam [2:0] ST_FINISH  = 3'd5;
  localparam [2:0] ST_RATIO   = 3'd6;

  // ---- Config ----
  reg        cfg_cont;
  reg  [2:0] cfg_mode;
  reg        cfg_charge_high;
  reg        cfg_en_a;
  reg        cfg_en_b;
  reg  [3:0] cfg_trip_n;
  reg  [3:0] cfg_repeats;
  reg [15:0] cfg_charge;
  reg [15:0] cfg_settle;
  reg [15:0] cfg_timeout;

  // ---- Results ----
  reg        busy;
  reg        done;
  reg        timeout_sticky;
  reg [15:0] count_a;
  reg [15:0] count_b;
  reg [15:0] result;
  reg signed [15:0] result_s;
  reg [15:0] sticky_min;
  reg [15:0] sticky_max;
  reg        sticky_valid;
  reg [15:0] avg_a;
  reg [15:0] avg_b;

  reg sense_oe_a, sense_oe_b;
  reg sense_out_a, sense_out_b;

  assign uio_out = {sense_out_b, sense_out_a, 6'b0};
  assign uio_oe  = {sense_oe_b,  sense_oe_a,  6'b0};
  assign uo_out  = {4'b0, timeout_sticky, done, busy, spi_miso};

  reg [2:0] pin_a_s, pin_b_s;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pin_a_s <= 3'b000;
      pin_b_s <= 3'b000;
    end else begin
      pin_a_s <= {pin_a_s[1:0], uio_in[SENSE_A]};
      pin_b_s <= {pin_b_s[1:0], uio_in[SENSE_B]};
    end
  end
  wire pin_a = pin_a_s[2];
  wire pin_b = pin_b_s[2];
  wire trip_level = cfg_charge_high ? 1'b0 : 1'b1;

  wire       spi_wr_stb;
  wire [6:0] spi_addr;
  wire [7:0] spi_wr_data;
  reg  [7:0] spi_rd_data;

  spi_slave_rw u_spi (
      .clk(clk), .rst_n(rst_n),
      .cs_n(spi_cs_n), .sck(spi_sck), .mosi(spi_mosi), .miso(spi_miso),
      .rd_data(spi_rd_data), .wr_stb(spi_wr_stb), .addr(spi_addr), .wr_data(spi_wr_data)
  );

  always @(*) begin
    case (spi_addr)
      7'h00: spi_rd_data = REG_ID;
      7'h01: spi_rd_data = REG_VERSION;
      7'h02: spi_rd_data = {5'b0, cfg_cont, 1'b0, 1'b0};
      7'h03: spi_rd_data = {1'b0, cfg_charge_high, 1'b0, cfg_en_b, cfg_en_a, cfg_mode};
      7'h04: spi_rd_data = cfg_charge[7:0];
      7'h05: spi_rd_data = cfg_charge[15:8];
      7'h06: spi_rd_data = cfg_settle[7:0];
      7'h07: spi_rd_data = cfg_settle[15:8];
      7'h08: spi_rd_data = cfg_timeout[7:0];
      7'h09: spi_rd_data = cfg_timeout[15:8];
      7'h0A: spi_rd_data = {cfg_trip_n, cfg_repeats};
      7'h0B: spi_rd_data = {4'b0, sticky_valid, timeout_sticky, done, busy};
      7'h0C: spi_rd_data = count_a[7:0];
      7'h0D: spi_rd_data = count_a[15:8];
      7'h0E: spi_rd_data = count_b[7:0];
      7'h0F: spi_rd_data = count_b[15:8];
      7'h10: spi_rd_data = result[7:0];
      7'h11: spi_rd_data = result[15:8];
      7'h12: spi_rd_data = result_s[7:0];
      7'h13: spi_rd_data = result_s[15:8];
      7'h14: spi_rd_data = sticky_min[7:0];
      7'h15: spi_rd_data = sticky_min[15:8];
      7'h16: spi_rd_data = sticky_max[7:0];
      7'h17: spi_rd_data = sticky_max[15:8];
      7'h18: spi_rd_data = avg_a[7:0];
      7'h19: spi_rd_data = avg_a[15:8];
      7'h1A: spi_rd_data = avg_b[7:0];
      7'h1B: spi_rd_data = avg_b[15:8];
      default: spi_rd_data = 8'h00;
    endcase
  end

  reg [2:0]  state;
  reg [15:0] tmr;
  reg [15:0] meas_cnt;
  reg [3:0]  trip_cnt;
  reg        active_is_b;
  reg [3:0]  rep_idx;
  reg [3:0]  reps_n;
  reg [1:0]  reps_shift;
  reg [18:0] sum_a;
  reg [18:0] sum_b;
  reg        start_pulse;
  reg        abort_pulse;
  reg        clr_sticky;

  reg [31:0] div_work;
  reg [15:0] div_den;
  reg [4:0]  div_i;

  wire [3:0] trip_need = (cfg_trip_n == 4'd0) ? 4'd1 : cfg_trip_n;
  wire       trip_raw  = active_is_b ? (pin_b == trip_level) : (pin_a == trip_level);
  wire       tripped   = (trip_cnt >= trip_need);

  wire [15:0] charge_n  = (cfg_charge  == 16'd0) ? 16'd1 : cfg_charge;
  wire [15:0] settle_n  = (cfg_settle  == 16'd0) ? 16'd1 : cfg_settle;
  wire [15:0] timeout_n = (cfg_timeout == 16'd0) ? 16'd1 : cfg_timeout;

  // Combinational divider step (restoring, 1 bit / cycle)
  wire [31:0] div_shl   = {div_work[30:0], 1'b0};
  wire [16:0] div_rem   = div_shl[31:15]; // 17-bit compare window
  // Use high 16 bits vs den
  wire [15:0] div_top   = div_shl[31:16];
  wire        div_ge    = (div_top >= div_den);
  wire [31:0] div_next  = div_ge ? {(div_top - div_den), div_shl[15:1], 1'b1} : div_shl;

  wire [15:0] fin_a = sum_a[18:0] >> reps_shift;
  wire [15:0] fin_b = sum_b[18:0] >> reps_shift;
  wire signed [16:0] fin_diff = $signed({1'b0, fin_a}) - $signed({1'b0, fin_b});

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      cfg_cont        <= 1'b0;
      cfg_mode        <= MODE_A;
      cfg_charge_high <= 1'b1;
      cfg_en_a        <= 1'b1;
      cfg_en_b        <= 1'b1;
      cfg_trip_n      <= 4'd1;
      cfg_repeats     <= 4'd1;
      cfg_charge      <= 16'd8;
      cfg_settle      <= 16'd2;
      cfg_timeout     <= 16'd1024;

      busy            <= 1'b0;
      done            <= 1'b0;
      timeout_sticky  <= 1'b0;
      count_a         <= 16'd0;
      count_b         <= 16'd0;
      result          <= 16'd0;
      result_s        <= 16'sd0;
      sticky_min      <= 16'hFFFF;
      sticky_max      <= 16'd0;
      sticky_valid    <= 1'b0;
      avg_a           <= 16'd0;
      avg_b           <= 16'd0;

      sense_oe_a      <= 1'b0;
      sense_oe_b      <= 1'b0;
      sense_out_a     <= 1'b0;
      sense_out_b     <= 1'b0;

      state           <= ST_IDLE;
      tmr             <= 16'd0;
      meas_cnt        <= 16'd0;
      trip_cnt        <= 4'd0;
      active_is_b     <= 1'b0;
      rep_idx         <= 4'd0;
      reps_n          <= 4'd1;
      reps_shift      <= 2'd0;
      sum_a           <= 19'd0;
      sum_b           <= 19'd0;
      start_pulse     <= 1'b0;
      abort_pulse     <= 1'b0;
      clr_sticky      <= 1'b0;
      div_work        <= 32'd0;
      div_den         <= 16'd1;
      div_i           <= 5'd0;
    end else begin
      start_pulse <= 1'b0;
      abort_pulse <= 1'b0;
      clr_sticky  <= 1'b0;

      if (spi_wr_stb) begin
        case (spi_addr)
          7'h02: begin
            if (spi_wr_data[0]) start_pulse <= 1'b1;
            cfg_cont <= spi_wr_data[1];
            if (spi_wr_data[2]) abort_pulse <= 1'b1;
          end
          7'h03: begin
            cfg_mode        <= spi_wr_data[2:0];
            cfg_en_a        <= spi_wr_data[3];
            cfg_en_b        <= spi_wr_data[4];
            cfg_charge_high <= spi_wr_data[6];
          end
          7'h04: cfg_charge[7:0]    <= spi_wr_data;
          7'h05: cfg_charge[15:8]   <= spi_wr_data;
          7'h06: cfg_settle[7:0]   <= spi_wr_data;
          7'h07: cfg_settle[15:8]  <= spi_wr_data;
          7'h08: cfg_timeout[7:0]  <= spi_wr_data;
          7'h09: cfg_timeout[15:8] <= spi_wr_data;
          7'h0A: begin
            cfg_repeats <= spi_wr_data[3:0];
            cfg_trip_n  <= spi_wr_data[7:4];
          end
          7'h1C: if (spi_wr_data[0]) clr_sticky <= 1'b1;
          default: ;
        endcase
      end

      if (clr_sticky) begin
        timeout_sticky <= 1'b0;
        sticky_min     <= 16'hFFFF;
        sticky_max     <= 16'd0;
        sticky_valid   <= 1'b0;
      end

      case (state)
        ST_IDLE: begin
          busy       <= 1'b0;
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (start_pulse || (cfg_cont && done && !abort_pulse)) begin
            done   <= 1'b0;
            busy   <= 1'b1;
            rep_idx <= 4'd0;
            // Clamp repeats to 1/2/4/8
            if (cfg_repeats <= 4'd1) begin
              reps_n <= 4'd1; reps_shift <= 2'd0;
            end else if (cfg_repeats <= 4'd2) begin
              reps_n <= 4'd2; reps_shift <= 2'd1;
            end else if (cfg_repeats <= 4'd4) begin
              reps_n <= 4'd4; reps_shift <= 2'd2;
            end else begin
              reps_n <= 4'd8; reps_shift <= 2'd3;
            end
            sum_a       <= 19'd0;
            sum_b       <= 19'd0;
            active_is_b <= (cfg_mode == MODE_B);
            if ((cfg_mode == MODE_A && !cfg_en_a) ||
                (cfg_mode == MODE_B && !cfg_en_b) ||
                (!cfg_en_a && !cfg_en_b)) begin
              // Nothing to measure — still publish zeros
              count_a <= 16'd0;
              count_b <= 16'd0;
              avg_a   <= 16'd0;
              avg_b   <= 16'd0;
              result  <= 16'd0;
              result_s<= 16'sd0;
              done    <= 1'b1;
              busy    <= 1'b0;
              state   <= ST_IDLE;
            end else begin
              state <= ST_CHARGE;
              tmr   <= charge_n;
            end
          end
        end

        ST_CHARGE: begin
          if (abort_pulse) begin
            sense_oe_a <= 1'b0;
            sense_oe_b <= 1'b0;
            busy       <= 1'b0;
            state      <= ST_IDLE;
          end else begin
            if (!active_is_b) begin
              sense_oe_a  <= cfg_en_a;
              sense_out_a <= cfg_charge_high;
              sense_oe_b  <= 1'b0;
            end else begin
              sense_oe_b  <= cfg_en_b;
              sense_out_b <= cfg_charge_high;
              sense_oe_a  <= 1'b0;
            end
            if (tmr <= 16'd1) begin
              sense_oe_a <= 1'b0;
              sense_oe_b <= 1'b0;
              tmr        <= settle_n;
              state      <= ST_SETTLE;
            end else
              tmr <= tmr - 16'd1;
          end
        end

        ST_SETTLE: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          trip_cnt   <= 4'd0;
          if (abort_pulse) begin
            busy  <= 1'b0;
            state <= ST_IDLE;
          end else if (tmr <= 16'd1) begin
            meas_cnt <= 16'd0;
            tmr      <= timeout_n;
            state    <= ST_MEASURE;
          end else
            tmr <= tmr - 16'd1;
        end

        ST_MEASURE: begin
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
          if (abort_pulse) begin
            busy  <= 1'b0;
            state <= ST_IDLE;
          end else begin
            if (trip_raw) begin
              if (trip_cnt != 4'hF)
                trip_cnt <= trip_cnt + 4'd1;
            end else
              trip_cnt <= 4'd0;

            if (tripped || (tmr <= 16'd1)) begin
              if (!tripped)
                timeout_sticky <= 1'b1;
              if (!active_is_b)
                sum_a <= sum_a + {3'b0, meas_cnt};
              else
                sum_b <= sum_b + {3'b0, meas_cnt};
              state <= ST_NEXT;
            end else begin
              meas_cnt <= meas_cnt + 16'd1;
              tmr      <= tmr - 16'd1;
            end
          end
        end

        ST_NEXT: begin
          if (abort_pulse) begin
            busy  <= 1'b0;
            state <= ST_IDLE;
          end else if ((cfg_mode == MODE_A_THEN_B || cfg_mode == MODE_DIFF_SUB ||
                        cfg_mode == MODE_DIFF_RATIO || cfg_mode == MODE_INTERLEAVE) &&
                       !active_is_b && cfg_en_b) begin
            active_is_b <= 1'b1;
            tmr         <= charge_n;
            state       <= ST_CHARGE;
          end else if (cfg_mode == MODE_INTERLEAVE && active_is_b && cfg_en_a &&
                       (rep_idx + 4'd1 < reps_n)) begin
            rep_idx     <= rep_idx + 4'd1;
            active_is_b <= 1'b0;
            tmr         <= charge_n;
            state       <= ST_CHARGE;
          end else if ((cfg_mode == MODE_A || cfg_mode == MODE_B) &&
                       (rep_idx + 4'd1 < reps_n)) begin
            rep_idx <= rep_idx + 4'd1;
            tmr     <= charge_n;
            state   <= ST_CHARGE;
          end else if ((cfg_mode == MODE_A_THEN_B || cfg_mode == MODE_DIFF_SUB ||
                        cfg_mode == MODE_DIFF_RATIO) && active_is_b &&
                       (rep_idx + 4'd1 < reps_n)) begin
            rep_idx     <= rep_idx + 4'd1;
            active_is_b <= 1'b0;
            tmr         <= charge_n;
            state       <= ST_CHARGE;
          end else
            state <= ST_FINISH;
        end

        ST_FINISH: begin
          count_a  <= fin_a;
          count_b  <= fin_b;
          avg_a    <= fin_a;
          avg_b    <= fin_b;
          result_s <= fin_diff[15:0];

          if (cfg_mode == MODE_DIFF_RATIO) begin
            div_den  <= (fin_b == 16'd0) ? 16'd1 : fin_b;
            // dividend = fin_a << 8 in low 24 bits of work; 16 shift steps
            div_work <= {8'b0, fin_a, 8'b0};
            div_i    <= 5'd16;
            state    <= ST_RATIO;
          end else begin
            if (cfg_mode == MODE_B)
              result <= fin_b;
            else if (cfg_mode == MODE_DIFF_SUB)
              result <= fin_diff[15:0];
            else
              result <= fin_a;

            if (!sticky_valid) begin
              sticky_min   <= (cfg_mode == MODE_B) ? fin_b :
                              (cfg_mode == MODE_DIFF_SUB) ? fin_diff[15:0] : fin_a;
              sticky_max   <= (cfg_mode == MODE_B) ? fin_b :
                              (cfg_mode == MODE_DIFF_SUB) ? fin_diff[15:0] : fin_a;
              sticky_valid <= 1'b1;
            end else if (cfg_mode == MODE_DIFF_SUB) begin
              if ($signed(fin_diff[15:0]) < $signed(sticky_min)) sticky_min <= fin_diff[15:0];
              if ($signed(fin_diff[15:0]) > $signed(sticky_max)) sticky_max <= fin_diff[15:0];
            end else if (cfg_mode == MODE_B) begin
              if (fin_b < sticky_min) sticky_min <= fin_b;
              if (fin_b > sticky_max) sticky_max <= fin_b;
            end else begin
              if (fin_a < sticky_min) sticky_min <= fin_a;
              if (fin_a > sticky_max) sticky_max <= fin_a;
            end

            done  <= 1'b1;
            busy  <= 1'b0;
            state <= ST_IDLE;
          end
        end

        ST_RATIO: begin
          if (div_i != 5'd0) begin
            div_work <= div_next;
            div_i    <= div_i - 5'd1;
          end else begin
            result   <= div_work[15:0];
            result_s <= fin_diff[15:0];
            if (!sticky_valid) begin
              sticky_min   <= div_work[15:0];
              sticky_max   <= div_work[15:0];
              sticky_valid <= 1'b1;
            end else begin
              if (div_work[15:0] < sticky_min) sticky_min <= div_work[15:0];
              if (div_work[15:0] > sticky_max) sticky_max <= div_work[15:0];
            end
            done  <= 1'b1;
            busy  <= 1'b0;
            state <= ST_IDLE;
          end
        end

        default: begin
          state      <= ST_IDLE;
          busy       <= 1'b0;
          sense_oe_a <= 1'b0;
          sense_oe_b <= 1'b0;
        end
      endcase
    end
  end

  wire _unused = &{ena, ui_in[7:3], uio_in[5:0], div_rem, div_shl, 1'b0};

endmodule
