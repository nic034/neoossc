//
// Copyright (C) 2015-2023  Markus Hiienkari <mhiienka@niksula.hut.fi>
//
// This file is part of Open Source Scan Converter project.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

module videogen (
    input pclk,
    input [11:0] xpos,
    input [10:0] ypos,
    output reg [7:0] R_out,
    output reg [7:0] G_out,
    output reg [7:0] B_out
);

//Parameters for 720x480@59.94Hz (858px x 525lines, pclk 27MHz -> 59.94Hz)
parameter   H_SYNCLEN       =   10'd62;
parameter   H_BACKPORCH     =   10'd60;
parameter   H_ACTIVE        =   10'd720;
parameter   H_FRONTPORCH    =   10'd16;
parameter   H_TOTAL         =   10'd858;

parameter   V_SYNCLEN       =   10'd6;
parameter   V_BACKPORCH     =   10'd30;
parameter   V_ACTIVE        =   10'd480;
parameter   V_FRONTPORCH    =   10'd9;
parameter   V_TOTAL         =   10'd525;

parameter   H_OVERSCAN      =   10'd40; //at both sides
parameter   V_OVERSCAN      =   10'd16; //top and bottom
parameter   H_AREA          =   10'd640;
parameter   V_AREA          =   10'd448;
parameter   H_GRADIENT      =   10'd512;
parameter   V_GRADIENT      =   10'd256;
parameter   V_GRAYRAMP      =   10'd84;
parameter   H_BORDER        =   ((H_AREA-H_GRADIENT)>>1);
parameter   V_BORDER        =   ((V_AREA-V_GRADIENT)>>1);

// Acquisition card. Eight bars run behind the centered black title panel.
// The glyph rows below come from the firmware's IBM VGA 8x8 OSD charset.
localparam [11:0] ACTIVE_X = {2'b0, H_ACTIVE};
localparam [10:0] ACTIVE_Y = {1'b0, V_ACTIVE};
localparam [11:0] BAR_WIDTH = ACTIVE_X / 12'd8;
localparam [11:0] TEXT_X = (ACTIVE_X - 12'd432) >> 1;
localparam [10:0] TEXT_Y = (ACTIVE_Y - 11'd40) >> 1;
localparam [11:0] PANEL_MARGIN_X = ACTIVE_X / 12'd10;

wire active = (xpos < H_ACTIVE) && (ypos < V_ACTIVE);
wire [2:0] bar = xpos < BAR_WIDTH ? 3'b111 :
                 xpos < 2*BAR_WIDTH ? 3'b110 :
                 xpos < 3*BAR_WIDTH ? 3'b011 :
                 xpos < 4*BAR_WIDTH ? 3'b010 :
                 xpos < 5*BAR_WIDTH ? 3'b101 :
                 xpos < 6*BAR_WIDTH ? 3'b100 :
                 xpos < 7*BAR_WIDTH ? 3'b001 : 3'b000;
wire panel = (xpos >= PANEL_MARGIN_X) && (xpos < ACTIVE_X - PANEL_MARGIN_X) &&
             (ypos >= TEXT_Y - 11'd36) && (ypos < TEXT_Y + 11'd76);
wire in_text = (xpos >= TEXT_X) && (xpos < TEXT_X + 12'd432) &&
               (ypos >= TEXT_Y) && (ypos < TEXT_Y + 11'd40);
wire [5:0] text_y = ypos[5:0] - TEXT_Y[5:0];
// Decode only the eight visible rows. Constant division in this pixel-clock
// path made the title miss TimeQuest setup by more than 11 ns on EP4CE15.
wire [2:0] text_line = text_y < 6'd5  ? 3'd0 :
                       text_y < 6'd10 ? 3'd1 :
                       text_y < 6'd15 ? 3'd2 :
                       text_y < 6'd20 ? 3'd3 :
                       text_y < 6'd25 ? 3'd4 :
                       text_y < 6'd30 ? 3'd5 :
                       text_y < 6'd35 ? 3'd6 : 3'd7;
reg [2:0] glyph_sub_x;
reg [6:0] glyph_x;
reg [2:0] glyph_y, bar_q;
reg active_q, panel_q, in_text_q;
reg [71:0] text_row;
reg [71:0] text_row_q;
reg [6:0] glyph_x_q;
reg [2:0] bar_qq, bar_qqq;
reg active_qq, panel_qq, in_text_qq;
reg active_qqq, panel_qqq, in_text_qqq;
reg text_bit_q;

always @(posedge pclk) begin
    // The title spans 72 glyph columns of six output pixels each. The
    // scanconverter supplies consecutive x coordinates; restart at the
    // title's left edge every line instead of dividing x by six in one cycle.
    if (xpos == TEXT_X) begin
        glyph_sub_x <= 0;
        glyph_x <= 0;
    end else if (glyph_sub_x == 3'd5) begin
        glyph_sub_x <= 0;
        glyph_x <= glyph_x + 1'b1;
    end else begin
        glyph_sub_x <= glyph_sub_x + 1'b1;
    end
    glyph_y <= text_line[2:0];
    bar_q <= bar;
    active_q <= active;
    panel_q <= panel;
    in_text_q <= in_text;
end

always @* begin
    // Store each 72-pixel glyph row in scan order so the hot pixel path has
    // a direct bit select instead of a 71-minus-column subtractor.
    case (glyph_y)
        3'd0: text_row = 72'h0f0c633c1e1e001c63;
        3'd1: text_row = 72'h061e67660c33003667;
        3'd2: text_row = 72'h06336f030c0700636f;
        3'd3: text_row = 72'h06337b030c0e00637b;
        3'd4: text_row = 72'h463f73730c38006373;
        3'd5: text_row = 72'h663363660c33003663;
        3'd6: text_row = 72'h7f33637c1e1e001c63;
        default: text_row = 0;
    endcase
end

// Select the row and its pixel on separate cycles. The card's coordinate
// tap in scanconverter advances by the same two cycles, preserving its
// placement while closing the maximum pixel-clock timing path.
always @(posedge pclk) begin
    text_row_q <= text_row;
    glyph_x_q <= glyph_x;
    bar_qq <= bar_q;
    active_qq <= active_q;
    panel_qq <= panel_q;
    in_text_qq <= in_text_q;
end

always @(posedge pclk) begin
    text_bit_q <= text_row_q[glyph_x_q];
    bar_qqq <= bar_qq;
    active_qqq <= active_qq;
    panel_qqq <= panel_qq;
    in_text_qqq <= in_text_qq;
end

always @(posedge pclk) begin
    if (!active_qqq)
        {R_out,G_out,B_out} <= 24'h000000;
    else if (panel_qqq)
        {R_out,G_out,B_out} <= {24{in_text_qqq && text_bit_q}};
    else
        {R_out,G_out,B_out} <= {{8{bar_qqq[2]}} & 8'hbf, {8{bar_qqq[1]}} & 8'hbf, {8{bar_qqq[0]}} & 8'hbf};
end

endmodule
