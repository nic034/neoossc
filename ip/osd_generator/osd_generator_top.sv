//
// Copyright (C) 2019-2020  Markus Hiienkari <mhiienka@niksula.hut.fi>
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

module osd_generator_top (
    // common
    input clk_i,
    input rst_i,
    // avalon slave
    input [31:0] avalon_s_writedata,
    output logic [31:0] avalon_s_readdata,
    input [7:0] avalon_s_address,
    input [3:0] avalon_s_byteenable,
    input avalon_s_write,
    input avalon_s_read,
    input avalon_s_chipselect,
    output avalon_s_waitrequest_n,
    // OSD interface
    input vclk,
    input [11:0] xpos,
    input [10:0] ypos,
    output reg osd_enable,
    output reg [2:0] osd_color
);

localparam CHAR_ROWS = 30;
localparam CHAR_COLS = 16;
localparam CHAR_SECTIONS = 2;
localparam CHAR_SEC_SEPARATOR = 2;

localparam BG_BLACK =   3'h0;
localparam BG_BLUE =    3'h1;
localparam BG_YELLOW =  3'h6;
localparam BG_WHITE =   3'h7;

localparam OSD_CONFIG_REGNUM =          8'hf0;
localparam OSD_ROW_LSEC_ENABLE_REGNUM = 8'hf1;
localparam OSD_ROW_RSEC_ENABLE_REGNUM = 8'hf2;
localparam OSD_ROW_COLOR_REGNUM =       8'hf3;

localparam OSD_VU_REGNUM = 8'hf4;
localparam OSD_ALERT_REGNUM = 8'hf5;
localparam OSD_SAVER_REGNUM = 8'hf6;
reg [31:0] osd_config;
reg [31:0] config_reg[OSD_ROW_LSEC_ENABLE_REGNUM:OSD_SAVER_REGNUM] /* synthesis ramstyle = "logic" */;

reg [11:0] xpos_osd_area_scaled, xpos_text_scaled;
reg [10:0] ypos_osd_area_scaled, ypos_text_scaled;
reg [7:0] x_ptr[2:5], y_ptr[2:5] /* synthesis ramstyle = "logic" */;
reg osd_text_act_lsec_x_hit, osd_text_act_lsec_en, osd_text_act_rsec_x_hit, osd_text_act_rsec_en, osd_text_act_y_hit;
reg osd_act_lsec_x_hit, osd_act_lsec_en, osd_act_rsec_x_hit, osd_act_rsec_en, osd_act_y_hit;
reg osd_text_act_pp[3:6], osd_act_pp[4:6];
reg [14:0] to_ctr, to_ctr_ms;
reg [3:0] glyph_pixels, glyph_select;
reg tile_pixel;
wire char_px = tile_pixel | (|(glyph_pixels & glyph_select));
reg [4:0] tile_modules_d, tile_modules_q;

wire render_enable = osd_config[0];
wire status_refresh = osd_config[1];
wire menu_active = osd_config[2];
wire [1:0] status_timeout = osd_config[4:3];
wire [2:0] x_offset = osd_config[7:5];
wire [2:0] y_offset = osd_config[10:8];
wire [1:0] x_size = osd_config[12:11];
wire [1:0] y_size = osd_config[14:13];
wire [2:0] border_color = osd_config[17:15];
wire [2:0] highlight_color = osd_config[20:18];
wire diag_tiles = osd_config[25];
wire status_black = diag_tiles || (osd_config[24] && !menu_active);

// Use the same character RAM and font for the lower alert. The CPU
// programs a line split above its top edge. A frame snapshot avoids
// changing scale midway through a scan. The first column is in the margin.
wire [31:0] alert_ctrl = config_reg[OSD_ALERT_REGNUM];
reg [31:0] alert_meta, alert_sync, alert_frame;
reg alert_line, alert_line_delayed;
always @(posedge vclk) begin
    alert_meta <= alert_ctrl;
    alert_sync <= alert_meta;
    if (xpos==0 && ypos==1) alert_frame <= alert_sync;
    alert_line <= alert_frame[31] && status_black && !diag_tiles &&
                  (ypos[10:3] >= alert_frame[27:20]);
end
// The alert alone uses 1.5x, 3x or 6x. For 0 <= p < 4096,
// (2731*p)>>12 is floor(2*p/3). Split the product shift and origin
// subtraction across two registers: the old combined path missed timing
// on the 165 MHz output clock after adding the saver icon.
(* multstyle = "dsp" *) reg [23:0] alert_x_product;
(* multstyle = "dsp" *) reg [22:0] alert_y_product;
reg [11:0] alert_x_div;
reg [10:0] alert_y_div;
always @(posedge vclk) begin
    alert_x_product <= xpos * 12'd2731;
    alert_y_product <= ypos * 12'd2731;
    alert_x_div <= alert_x_product[23:12] >> alert_frame[17:16];
    alert_y_div <= alert_y_product[22:12] >> alert_frame[19:18];
    alert_line_delayed <= alert_line;
end
wire [11:0] alert_x = alert_x_div - {4'd0,alert_frame[7:0]};
wire [10:0] alert_y = alert_y_div - {{3{alert_frame[15]}},alert_frame[15:8]};
// Keep the normal origin bits in place. In B/W tile mode the unused
// border color and reserved bits extend the origin in four-pixel steps.
wire [10:0] origin_x = {diag_tiles ? osd_config[31:27] : 5'd0,
                         x_offset, diag_tiles && border_color[0], 2'b00};
wire [9:0] origin_y = {diag_tiles ? {border_color[2],osd_config[23:21]} : 4'd0,
                       y_offset, diag_tiles && border_color[1], 2'b00};
wire [11:0] xpos_scaled_w = alert_line_delayed ? alert_x : (xpos >> x_size)-{1'b0,origin_x};
wire [10:0] ypos_scaled_w = alert_line_delayed ? alert_y : (ypos >> y_size)-{1'b0,origin_y};
// Only the five dedicated left-hand rows are visible below the split.
wire [31:0] rows_left = alert_line_delayed ? 32'h001f0000 : config_reg[OSD_ROW_LSEC_ENABLE_REGNUM];
wire [31:0] rows_right = alert_line_delayed ? 32'd0 : config_reg[OSD_ROW_RSEC_ENABLE_REGNUM];
wire [7:0] rom_rdaddr;
wire [0:7] char_data[7:0];
wire [4:0] char_row = (ypos_text_scaled >> 3);
wire [5:0] raw_char_col = xpos_text_scaled[8:3];
wire [5:0] char_col = (raw_char_col >= CHAR_COLS && !diag_tiles) ?
    raw_char_col - CHAR_SEC_SEPARATOR : raw_char_col;
wire [9:0] char_idx = 32*char_row + char_col;
// Rows 0..30 are visible inside osd_act_y_hit. Calculate the two border
// row selectors alongside ypos_osd_area_scaled, one pipeline stage before
// the register-bank lookup on the 165 MHz pixel clock.
wire [7:0] osd_area_y_next = ypos_text_scaled[7:0] + 8'd4;
wire [4:0] osd_area_row_next = osd_area_y_next[7:3];
reg [4:0] osd_area_row;
reg [31:0] area_left, area_right;
reg row_highlight;

assign avalon_s_waitrequest_n = 1'b1;

char_array char_array_inst (
    .byteena_a(avalon_s_byteenable),
    .data(avalon_s_writedata),
    .rdaddress(char_idx),
    .rdclock(vclk),
    .wraddress(avalon_s_address),
    .wrclock(clk_i),
    .wren(avalon_s_chipselect && avalon_s_write && (avalon_s_address < CHAR_ROWS*CHAR_COLS*CHAR_SECTIONS)),
    .q(rom_rdaddr)
);

char_rom char_rom_inst (
    .clock(vclk),
    .address(rom_rdaddr),
    .q({char_data[7],char_data[6],char_data[5],char_data[4],char_data[3],char_data[2],char_data[1],char_data[0]})
);

// Pipeline structure
// |    0     |    1     |    2    |    3    |    4    |    5    |   6    |
// |----------|----------|---------|---------|---------|---------|--------|
// > POS_TEXT | POS_AREA |         |         |         |         |        |
// >          |   PTR    |   PTR   |   PTR   |   PTR   |         |        |
// >          |  ENABLE  | ENABLE  | ENABLE  | ENABLE  | ENABLE  | ENABLE |
// >          |  INDEX   |  INDEX  |         |         |         |        |
// >          |          |         | CHARROM | CHARROM | CHAR_PX | COLOR  |
// Compact stereo monitor. One write packs both channels, peak markers,
// left origin, scale and enable. Sample once per frame outside its area.
wire [31:0] vu_ctrl = config_reg[OSD_VU_REGNUM];
reg [31:0] vu_meta, vu_sync, vu_frame;
reg [11:0] vu_x1, vu_x2;
reg [10:0] vu_y1;
reg [3:0] vu_y2;
reg vu_line2;
reg [3:0] vu_level3, vu_peak3;
reg [3:0] vu_segment3;
reg vu_mark3, vu_gap3, vu_bar3, vu_letter3;
reg [2:0] vu_color4, vu_color5, vu_color6;
reg [6:3] vu_hit;
wire [5:0] vu_x = vu_x2[5:0];
// Two pixels of color and one gap per segment. Constant lookup avoids
// synthesizing a divider on the 165 MHz clock. Index 0 is the left edge.
localparam [63:0] VU_MARK = 64'h0002492492492480;
localparam [63:0] VU_GAP = VU_MARK << 2;
localparam [255:0] VU_SEGMENTS = {48'b0, 12'heee,12'hddd,12'hccc,12'hbbb,
    12'haaa,12'h999,12'h888,12'h777,12'h666,12'h555,12'h444,12'h333,
    12'h222,12'h111,12'h000,28'b0};
wire vu_l = (vu_y2>=3 && vu_y2<=7) && (vu_x==2 || (vu_y2==7 && (vu_x==3 || vu_x==4)));
wire vu_r = (vu_y2>=9 && vu_y2<=13) &&
    (vu_x==2 || (vu_x==3 && (vu_y2==9 || vu_y2==11)) ||
     (vu_x==4 && (vu_y2==10 || vu_y2>=12)));

always @(posedge vclk) begin
    vu_meta <= vu_ctrl;
    vu_sync <= vu_meta;
    if (xpos==0 && ypos==1) vu_frame <= vu_sync;

    vu_x1 <= xpos >> vu_frame[28:27];
    vu_y1 <= ypos >> vu_frame[30:29];
    vu_x2 <= vu_x1 - {1'b0,vu_frame[26:16]};
    vu_y2 <= vu_y1[3:0];
    vu_line2 <= vu_y1>=2 && vu_y1<15 && vu_frame[31] &&
                render_enable && !menu_active && !diag_tiles && to_ctr_ms==0;
    vu_hit[3] <= vu_line2 && vu_x2<56;
    vu_hit[6:4] <= vu_hit[5:3];
    vu_letter3 <= vu_l || vu_r;
    vu_bar3 <= vu_x>=7 && vu_x<52 &&
               ((vu_y2>=4 && vu_y2<=6) || (vu_y2>=10 && vu_y2<=12));
    vu_segment3 <= VU_SEGMENTS[4*vu_x+:4];
    vu_gap3 <= VU_GAP[vu_x];
    vu_mark3 <= VU_MARK[vu_x];
    vu_level3 <= vu_y2[3] ? vu_frame[11:8] : vu_frame[3:0];
    vu_peak3 <= vu_y2[3] ? vu_frame[15:12] : vu_frame[7:4];

    if (vu_letter3 || (vu_bar3 && vu_mark3 && vu_segment3+4'd1==vu_peak3))
        vu_color4 <= BG_WHITE;
    else if (!vu_bar3 || vu_gap3 || vu_segment3>=vu_level3)
        vu_color4 <= BG_BLACK;
    else if (vu_segment3>=13) vu_color4 <= 3'b100;
    else if (vu_segment3>=11) vu_color4 <= BG_YELLOW;
    else vu_color4 <= 3'b010;
    vu_color5 <= vu_color4;
    vu_color6 <= vu_color5;
end

// Delta Island menu badge, 16 x 16 OSD pixels. White surround, black
// base and left sail, cyan right sail. Attach below the 9 home rows.
// Reuse the normal glyph pipeline at row 10, columns 2..13 for the name.
reg [11:0] badge_x;
reg [10:0] badge_y;
reg [6:2] badge_hit;
reg [3:0] badge_col;
reg [6:2] badge_name, badge_text;
reg [15:0] black, cyan;
reg [2:0] badge3, badge4, badge5, badge6;
// Reuse the existing 16x16 badge artwork. The controller supplies an origin
// in scaled output pixels; snapshot it once per frame to avoid tearing.
// The existing alert DSP product equals floor(2*x/3) after shift by 12.
// Shift by 13 instead to get floor(x/3), then apply the original scale.
// This triples only the idle logo without adding another divider or DSP.
wire [31:0] saver_ctrl = config_reg[OSD_SAVER_REGNUM];
reg [31:0] saver_meta, saver_sync, saver_frame;
always @(posedge vclk) begin
    saver_meta <= saver_ctrl;
    saver_sync <= saver_meta;
    if (xpos==0 && ypos==1) saver_frame <= saver_sync;
    badge_x <= saver_frame[31] ? ({1'b0,alert_x_product[23:13]} >> saver_frame[24:23]) - saver_frame[11:0] : xpos >> x_size;
    badge_y <= saver_frame[31] ? ({1'b0,alert_y_product[22:13]} >> saver_frame[24:23]) - saver_frame[22:12] : ypos >> y_size;
    badge_hit[2] <= saver_frame[31] ? (!menu_active && !diag_tiles && badge_x<16 && badge_y<16) :
                    (render_enable && menu_active && osd_config[26] && !diag_tiles &&
                     badge_x>=20 && badge_x<140 && badge_y>=100 && badge_y<116);
    badge_name[2] <= !saver_frame[31] && badge_x>=36;
    badge_name[6:3] <= badge_name[5:2];
    badge_text[2] <= !saver_frame[31] && badge_x>=40 && badge_x<136 && badge_y>=104 && badge_y<112;
    badge_text[6:3] <= badge_text[5:2];
    badge_hit[6:3] <= badge_hit[5:2];
    badge_col <= saver_frame[31] ? badge_x[3:0] : badge_x[3:0]-4'd4;
    case (saver_frame[31] ? badge_y[3:0] : badge_y[3:0]-4'd4)
        4'd0: {black,cyan} <= 32'h0000_0000;
        4'd1: {black,cyan} <= 32'h0000_0100;
        4'd2: {black,cyan} <= 32'h0040_0100;
        4'd3: {black,cyan} <= 32'h0040_0300;
        4'd4: {black,cyan} <= 32'h0060_0300;
        4'd5: {black,cyan} <= 32'h0060_0700;
        4'd6: {black,cyan} <= 32'h0070_0700;
        4'd7: {black,cyan} <= 32'h0070_0e00;
        4'd8: {black,cyan} <= 32'h0078_0c00;
        4'd9: {black,cyan} <= 32'h0078_1800;
        4'd10: {black,cyan} <= 32'h003c_1000;
        4'd11: {black,cyan} <= 32'h020c_2000;
        4'd12: {black,cyan} <= 32'h0fc6_4000;
        4'd13: {black,cyan} <= 32'h1ff2_0000;
        4'd14: {black,cyan} <= 32'h7ffc_0000;
        4'd15: {black,cyan} <= 32'h0000_0000;
    endcase
    badge3 <= black[badge_col] ? BG_BLACK : cyan[badge_col] ? 3'b011 : BG_WHITE;
    badge4 <= badge3;
    badge5 <= badge4;
    badge6 <= badge5;
end

integer idx, pp_idx;
always @(posedge vclk) begin
    xpos_text_scaled <= xpos_scaled_w;
    ypos_text_scaled <= ypos_scaled_w;

    xpos_osd_area_scaled <= xpos_text_scaled + 3'h4;
    ypos_osd_area_scaled <= ypos_text_scaled + 3'h4;
    osd_area_row <= osd_area_row_next;
    area_left <= rows_left | (rows_left<<1);
    area_right <= rows_right | (rows_right<<1);
    row_highlight <= alert_line_delayed ? !y_ptr[5][3] :
                     config_reg[OSD_ROW_COLOR_REGNUM][y_ptr[5][7:3]];

    x_ptr[2] <= xpos_text_scaled[7:0];
    y_ptr[2] <= ypos_text_scaled[7:0];
    for(pp_idx = 3; pp_idx <= 5; pp_idx = pp_idx+1) begin
        x_ptr[pp_idx] <= x_ptr[pp_idx-1];
        y_ptr[pp_idx] <= y_ptr[pp_idx-1];
    end

    osd_text_act_lsec_x_hit <= (xpos_text_scaled < 8*CHAR_COLS);
    osd_text_act_lsec_en <= rows_left[ypos_text_scaled/8];
    osd_text_act_rsec_x_hit <= (xpos_text_scaled >= 8*(CHAR_COLS+(diag_tiles ? 0 : CHAR_SEC_SEPARATOR))) &
                               (xpos_text_scaled < 8*(2*CHAR_COLS+(diag_tiles ? 0 : CHAR_SEC_SEPARATOR)));
    osd_text_act_rsec_en <= rows_right[ypos_text_scaled/8];
    osd_text_act_y_hit <= (ypos_text_scaled < 8*CHAR_ROWS);
    osd_text_act_pp[3] <= render_enable &
                          (menu_active || (to_ctr_ms > 0)) &
                          ((osd_text_act_lsec_x_hit & osd_text_act_lsec_en) | (osd_text_act_rsec_x_hit & osd_text_act_rsec_en)) & osd_text_act_y_hit;
    for(pp_idx = 4; pp_idx <= 6; pp_idx = pp_idx+1) begin
        osd_text_act_pp[pp_idx] <= osd_text_act_pp[pp_idx-1];
    end

    osd_act_lsec_x_hit <= (xpos_osd_area_scaled/8 < (CHAR_COLS+1));
    // The upper four pixels of an isolated row share the preceding border.
    osd_act_lsec_en <= area_left[osd_area_row];
    osd_act_rsec_x_hit <= (xpos_osd_area_scaled/8 >= (CHAR_COLS+1)) &
                          (xpos_osd_area_scaled/8 < (2*CHAR_COLS+(diag_tiles ? 0 : CHAR_SEC_SEPARATOR)+1));
    osd_act_rsec_en <= area_right[osd_area_row];
    osd_act_y_hit <= (ypos_osd_area_scaled < 8*(CHAR_ROWS+1));
    osd_act_pp[4] <= render_enable &
                     (menu_active || (to_ctr_ms > 0)) &
                     ((osd_act_lsec_x_hit & osd_act_lsec_en) | (osd_act_rsec_x_hit & osd_act_rsec_en)) & osd_act_y_hit;
    for(pp_idx = 5; pp_idx <= 6; pp_idx = pp_idx+1) begin
        osd_act_pp[pp_idx] <= osd_act_pp[pp_idx-1];
    end

    // Codes 0–15 are tile masks in diagnostic mode. Higher codes draw glyphs.
    // Match the two-cycle glyph ROM latency on both paths.
    tile_modules_d <= {rom_rdaddr[7:4] == 4'h0, rom_rdaddr[3:0]};
    tile_modules_q <= tile_modules_d;
    // Divide the 64-bit glyph lookup across the pixel and color stages.
    // Each group selects one pixel from two adjacent rows of the ROM.
    for (pp_idx = 0; pp_idx < 4; pp_idx = pp_idx+1)
        glyph_pixels[pp_idx] <= char_data[2*pp_idx + y_ptr[5][0]][x_ptr[5][2:0]];
    glyph_select <= 4'b0001 << y_ptr[5][2:1];
    tile_pixel <= 1'b0;
    if (diag_tiles && tile_modules_q[4]) begin
        glyph_select <= 4'b0000;
        tile_pixel <= tile_modules_q[{1'b0, y_ptr[5][2], x_ptr[5][2]}];
    end

    osd_enable <= osd_act_pp[6] || vu_hit[6] || badge_hit[6];

    if (badge_hit[6]) begin
        osd_color <= badge_name[6] ? ((badge_text[6] && char_px) ? BG_WHITE : BG_BLACK) : badge6;
    end else if (vu_hit[6]) begin
        osd_color <= vu_color6;
    end else if (alert_line_delayed) begin
        osd_color <= (osd_text_act_pp[6] && char_px) ?
                     (row_highlight ? BG_YELLOW : BG_WHITE) : BG_BLUE;
    end else if (osd_text_act_pp[6]) begin
        if (char_px) begin
            osd_color <= (!status_black && row_highlight) ? highlight_color : BG_WHITE;
        end else begin
            osd_color <= status_black ? BG_BLACK : BG_BLUE;
        end
    end else begin // border
        osd_color <= status_black ? BG_BLACK : border_color;
    end
end

// OSD status timeout counters
always @(posedge clk_i)
begin
    if (status_refresh) begin
        to_ctr <= 15'd0;
        case (status_timeout)
            default: to_ctr_ms <= 2000; // 2s
            2'b01:   to_ctr_ms <= 5000; // 5s
            2'b10:   to_ctr_ms <= 10000; // 10s
            2'b11:   to_ctr_ms <= 0;    // off
        endcase
    end else begin
        if (to_ctr == 27000-1) begin
            to_ctr <= 0;
            if (to_ctr_ms != 15'h0)
                to_ctr_ms <= to_ctr_ms - 1'b1;
        end else begin
            to_ctr <= to_ctr + 1'b1;
        end
    end
end

// Avalon register interface
always @(posedge clk_i or posedge rst_i) begin
    if (rst_i) begin
        osd_config <= 32'h0;
    end else begin
        if (avalon_s_chipselect && avalon_s_write && (avalon_s_address==OSD_CONFIG_REGNUM)) begin
            if (avalon_s_byteenable[3])
                osd_config[31:24] <= avalon_s_writedata[31:24];
            if (avalon_s_byteenable[2])
                osd_config[23:16] <= avalon_s_writedata[23:16];
            if (avalon_s_byteenable[1])
                osd_config[15:8] <= avalon_s_writedata[15:8];
            if (avalon_s_byteenable[0])
                osd_config[7:0] <= avalon_s_writedata[7:0];
        end else begin
            osd_config[1] <= 1'b0; // reset timer refresh bit
        end
    end
end

genvar i;
generate
    for (i=OSD_ROW_LSEC_ENABLE_REGNUM; i <= OSD_SAVER_REGNUM; i++) begin : gen_reg
        always @(posedge clk_i or posedge rst_i) begin
            if (rst_i) begin
                config_reg[i] <= 0;
            end else begin
                if (avalon_s_chipselect && avalon_s_write && (avalon_s_address==i)) begin
                    if (avalon_s_byteenable[3])
                        config_reg[i][31:24] <= avalon_s_writedata[31:24];
                    if (avalon_s_byteenable[2])
                        config_reg[i][23:16] <= avalon_s_writedata[23:16];
                    if (avalon_s_byteenable[1])
                        config_reg[i][15:8] <= avalon_s_writedata[15:8];
                    if (avalon_s_byteenable[0])
                        config_reg[i][7:0] <= avalon_s_writedata[7:0];
                end
            end
        end
    end
endgenerate


always @(*) begin
    if (avalon_s_chipselect && avalon_s_read) begin
        case (avalon_s_address)
            OSD_CONFIG_REGNUM:              avalon_s_readdata = osd_config;
            OSD_ROW_LSEC_ENABLE_REGNUM:     avalon_s_readdata = rows_left;
            OSD_ROW_RSEC_ENABLE_REGNUM:     avalon_s_readdata = rows_right;
            OSD_ROW_COLOR_REGNUM:           avalon_s_readdata = config_reg[OSD_ROW_COLOR_REGNUM];
            default:                        avalon_s_readdata = 32'h00000000;
        endcase
    end else begin
        avalon_s_readdata = 32'h00000000;
    end
end

endmodule
