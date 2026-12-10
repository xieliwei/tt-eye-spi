/*
 * Copyright (c) 2026 xieliwei
 * SPDX-License-Identifier: Apache-2.0
 *
 * SPI Mode 0 slave, 16-bit frames:
 *   bit0     = R/W (1=write, 0=read)
 *   bit1..7  = addr[6:0]
 *   bit8..15 = data[7:0]
 * Sample MOSI on SCK rising edge; update MISO on SCK falling edge.
 * Keep SCK <= clk/4.
 */

`default_nettype none

module spi_slave_rw (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       cs_n,
    input  wire       sck,
    input  wire       mosi,
    output wire       miso,
    input  wire [7:0] rd_data,
    output reg        wr_stb,
    output reg  [6:0] addr,
    output reg  [7:0] wr_data
);

  reg [2:0] sck_s;
  reg [2:0] cs_s;
  reg [1:0] mosi_s;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sck_s  <= 3'b000;
      cs_s   <= 3'b111;
      mosi_s <= 2'b00;
    end else begin
      sck_s  <= {sck_s[1:0], sck};
      cs_s   <= {cs_s[1:0], cs_n};
      mosi_s <= {mosi_s[0], mosi};
    end
  end

  wire cs_active = ~cs_s[1];
  wire sck_rise  = (sck_s[2:1] == 2'b01);
  wire sck_fall  = (sck_s[2:1] == 2'b10);
  wire mosi_q    = mosi_s[1];

  reg [3:0] bit_cnt;
  reg       rw_bit;
  reg [6:0] addr_s;
  reg [7:0] sh_in;
  reg [7:0] sh_out;

  assign miso = cs_active ? sh_out[7] : 1'b0;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bit_cnt <= 4'd0;
      rw_bit  <= 1'b0;
      addr_s  <= 7'd0;
      sh_in   <= 8'd0;
      sh_out  <= 8'd0;
      wr_stb  <= 1'b0;
      addr    <= 7'd0;
      wr_data <= 8'd0;
    end else begin
      wr_stb <= 1'b0;

      if (!cs_active) begin
        bit_cnt <= 4'd0;
        sh_out  <= 8'd0;
      end else begin
        if (sck_rise) begin
          if (bit_cnt == 4'd0) begin
            rw_bit <= mosi_q;
          end else if (bit_cnt <= 4'd7) begin
            addr_s <= {addr_s[5:0], mosi_q};
          end else begin
            sh_in <= {sh_in[6:0], mosi_q};
          end

          if (bit_cnt == 4'd7)
            addr <= {addr_s[5:0], mosi_q};

          if (bit_cnt == 4'd15) begin
            if (rw_bit) begin
              wr_data <= {sh_in[6:0], mosi_q};
              wr_stb  <= 1'b1;
            end
            bit_cnt <= 4'd0;
          end else begin
            bit_cnt <= bit_cnt + 4'd1;
          end
        end

        // Load / shift MISO on falling edge (Mode 0).
        if (sck_fall) begin
          if (bit_cnt == 4'd8)
            sh_out <= rd_data;
          else if (bit_cnt > 4'd8)
            sh_out <= {sh_out[6:0], 1'b0};
        end
      end
    end
  end

endmodule
