// SPDX-License-Identifier: GPL-3.0-or-later
// PINNED OSSC v1.12 (429b0f7) production RTL; NOT complete hardware.
// TVP parallel digital samples -> real tvp7002_frontend -> real scanconverter
// -> ossc.v-style registered parallel IT6613 pins.
// The scanconverter is in ext_sync_mode (bypassing linebuf); PLL, ADC analog
// acquisition, genuine IT6613 chip and TMDS PHY are NOT simulated here.
module neoossc_rtl_video_link #(
    parameter integer USE_LINEBUF=0, // 0=bypass smoke; 1=BRAM experiment
    parameter integer SEPARATE_CLOCKS=0 // 1=capture and output have separate source clocks
) (
    input clk,
    input clk_out, // used ONLY with SEPARATE_CLOCKS=1
    input clk_measure,
    input reset_n,
    input frame_start,
    input [7:0] tvp_r,
    input [7:0] tvp_g,
    input [7:0] tvp_b,
    input tvp_hs,
    input tvp_vs,
    output reg [7:0] it_r,
    output reg [7:0] it_g,
    output reg [7:0] it_b,
    output reg it_hs,
    output reg it_vs,
    output reg it_de,
    output reg [11:0] it_x,
    output reg [10:0] it_y,
    output fe_datavalid,
    output fe_de,
    output [10:0] fe_vtotal,
    output lb_write_event
);
    // Explicit independent clock input is selected at elaboration time.
    // Default maintains backward compatibility with all v0.38-0.44 benches.
    // The stock RTL source itself is not modified.
    wire pclk_output = (SEPARATE_CLOCKS != 0) ? clk_out : clk;

    localparam [31:0] H_CONFIG =
        (32'd28 << 24) | (32'd320 << 12) | 32'd384;
    localparam [31:0] V_CONFIG =
        (32'd224 << 20) | (32'd264 << 9) | 32'd28;
    localparam [31:0] V_CONFIG_2 = (32'd16 << 4) | 32'd8;
    localparam [31:0] XY_CONFIG = (32'd2047 << 12) | 32'd4095;

    wire [7:0] fr, fg, fb;
    wire fhs, fvs, ffid, finterlace, f_frame_change;
    wire [10:0] fx, fy;
    wire [19:0] pcnt_field;
    wire [7:0] hsync_width;
    wire sync_active;
    wire sof_scaler;
    tvp7002_frontend fe (
        .PCLK_i(clk), .CLK_MEAS_i(clk_measure), .reset_n(reset_n),
        .R_i(tvp_r), .G_i(tvp_g), .B_i(tvp_b),
        .HS_i(tvp_hs), .VS_i(tvp_vs),
        .HSYNC_i(tvp_hs), .VSYNC_i(tvp_vs),
        .DE_i(1'b0), .FID_i(1'b0),
        .sogref_update_i(1'b0), .vsync_i_type(1'b1),
        .hv_in_config(H_CONFIG), .hv_in_config2(V_CONFIG),
        .hv_in_config3(V_CONFIG_2), .misc_config(32'd0),
        .R_o(fr), .G_o(fg), .B_o(fb),
        .HSYNC_o(fhs), .VSYNC_o(fvs), .DE_o(fe_de),
        .FID_o(ffid), .interlace_flag(finterlace),
        .datavalid_o(fe_datavalid), .xpos_o(fx), .ypos_o(fy),
        .vtotal(fe_vtotal), .frame_change(f_frame_change),
        .sof_scaler(sof_scaler), .pcnt_field(pcnt_field),
        .hsync_width(hsync_width), .sync_active(sync_active)
    );

    wire [7:0] sr, sg, sb;
    wire shs, svs, sde, sc_pclk;
    wire [11:0] sx;
    wire [10:0] sy;
    scanconverter #(.EMIF_ENABLE(0), .NUM_LINE_BUFFERS(2)) sc (
        .PCLK_CAP_i(clk), .PCLK_OUT_i(pclk_output), .reset_n(reset_n),
        .R_i(fr), .G_i(fg), .B_i(fb),
        .HSYNC_i(fhs), .VSYNC_i(fvs), .DE_i(fe_de),
        .FID_i(ffid), .datavalid_i(fe_datavalid),
        .interlaced_in_i(finterlace), .frame_change_i(f_frame_change),
        .xpos_i(fx), .ypos_i(fy), .h_in_active(12'd320),
        .hv_out_config(H_CONFIG), .hv_out_config2(V_CONFIG),
        .hv_out_config3(V_CONFIG_2),
        .xy_out_config(XY_CONFIG), .xy_out_config2(32'd0),
        .misc_config(32'd0), .sl_config(32'd0),
        .sl_config2(32'd0), .sl_config3(32'd0),
        .testpattern_enable(1'b0), .lb_enable(USE_LINEBUF != 0),
        .ext_sync_mode(USE_LINEBUF == 0),
        .ext_frame_change_i((USE_LINEBUF == 0) ? frame_start : 1'b0),
        .ext_R_i((USE_LINEBUF == 0) ? fr : 8'h00),
        .ext_G_i((USE_LINEBUF == 0) ? fg : 8'h00),
        .ext_B_i((USE_LINEBUF == 0) ? fb : 8'h00),
        .PCLK_o(sc_pclk), .R_o(sr), .G_o(sg), .B_o(sb),
        .HSYNC_o(shs), .VSYNC_o(svs), .DE_o(sde),
        .xpos_o(sx), .ypos_o(sy), .resync_strobe(),
        .emif_br_clk(1'b0), .emif_br_reset(1'b0),
        .emif_rd_addr(), .emif_rd_read(), .emif_rd_rdata(256'd0),
        .emif_rd_waitrequest(1'b0), .emif_rd_readdatavalid(1'b0),
        .emif_rd_burstcount(), .emif_wr_addr(), .emif_wr_write(),
        .emif_wr_wdata(), .emif_wr_waitrequest(1'b0),
        .emif_wr_burstcount()
    );

    // Test-only witness: original linebuf_top.v has an UNNAMED generate-if
    // EMIF branch, elaborated as genblk1. Its linebuf_wren exists only in
    // the non-EMIF branch. Elaborate this monitor only in RAM test mode.
    generate if (USE_LINEBUF != 0) begin : linebuf_probe
        assign lb_write_event = sc.linebuf_top_inst.genblk1.linebuf_wren;
    end else begin : no_linebuf_probe
        assign lb_write_event = 1'b0;
    end endgenerate

    // RTL of the last registered RGB / HS / VS / DE pins from rtl/ossc.v.
    // The physical IT6613 is a separate I2C-configured TMDS serializer.
    always @(posedge pclk_output) begin
        it_r <= sr; it_g <= sg; it_b <= sb;
        it_hs <= shs; it_vs <= svs; it_de <= sde;
        it_x <= sx; it_y <= sy;
    end
endmodule
