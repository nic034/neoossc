// SPDX-License-Identifier: GPL-3.0-or-later
// Digital test bridge from TVP samples to the registered HDMI transmitter pins.
module video_bridge (
    input pclk_in, pclk_out, clk27, reset_n,
    input tvp_hs, tvp_vs,
    input [23:0] tvp_rgb,
    input [31:0] h_in, v_in, ext_in, h_out, v_out, ext_out,
    input [31:0] xy, crop, misc, sl, sl2, sl3,
    output sync, interlaced,
    output [10:0] input_lines,
    output [19:0] field_clocks,
    output reg hs, vs, de,
    output reg [23:0] rgb,
    output [29:0] tmds
);
    wire [23:0] captured, converted;
    wire cap_hs, cap_vs, cap_de, fid, valid, frame_change;
    wire out_hs, out_vs, out_de, out_clk;
    wire [10:0] x_in, y_in;

    tvp7002_frontend frontend (
        .PCLK_i(pclk_in), .CLK_MEAS_i(clk27), .reset_n(reset_n),
        .R_i(tvp_rgb[23:16]), .G_i(tvp_rgb[15:8]), .B_i(tvp_rgb[7:0]),
        .HS_i(tvp_hs), .VS_i(tvp_vs), .HSYNC_i(tvp_hs), .VSYNC_i(tvp_vs),
        .DE_i(1'b0), .FID_i(1'b0), .sogref_update_i(1'b0), .vsync_i_type(1'b1),
        .hv_in_config(h_in), .hv_in_config2(v_in), .hv_in_config3(ext_in),
        .misc_config(misc), .lumacode_data(32'd0),
        .R_o(captured[23:16]), .G_o(captured[15:8]), .B_o(captured[7:0]),
        .HSYNC_o(cap_hs), .VSYNC_o(cap_vs), .DE_o(cap_de), .FID_o(fid),
        .interlace_flag(interlaced), .datavalid_o(valid), .xpos_o(x_in), .ypos_o(y_in),
        .vtotal(input_lines), .frame_change(frame_change), .sof_scaler(),
        .pcnt_field(field_clocks), .hsync_width(), .sync_active(sync),
        .lumacode_addr(), .lumacode_rden(), .rgb_meter_o()
    );

    scanconverter #(.EMIF_ENABLE(0), .NUM_LINE_BUFFERS(32)) converter (
        .PCLK_CAP_i(pclk_in), .PCLK_OUT_i(pclk_out), .reset_n(reset_n),
        .R_i(captured[23:16]), .G_i(captured[15:8]), .B_i(captured[7:0]),
        .HSYNC_i(cap_hs), .VSYNC_i(cap_vs), .DE_i(cap_de), .FID_i(fid),
        .datavalid_i(valid), .interlaced_in_i(interlaced), .frame_change_i(frame_change),
        .xpos_i(x_in), .ypos_i(y_in), .h_in_active(h_in[23:12]),
        .hv_out_config(h_out), .hv_out_config2(v_out), .hv_out_config3(ext_out),
        .xy_out_config(xy), .xy_out_config2(crop), .misc_config(misc),
        .sl_config(sl), .sl_config2(sl2), .sl_config3(sl3),
        .testpattern_enable(1'b0), .lb_enable(1'b1), .ext_sync_mode(1'b0),
        .ext_frame_change_i(1'b0), .ext_R_i(8'd0), .ext_G_i(8'd0), .ext_B_i(8'd0),
        .PCLK_o(out_clk), .R_o(converted[23:16]), .G_o(converted[15:8]), .B_o(converted[7:0]),
        .HSYNC_o(out_hs), .VSYNC_o(out_vs), .DE_o(out_de), .xpos_o(), .ypos_o(),
        .x_ctr_shmask(), .y_ctr_shmask(), .shmask_data(12'd0), .resync_strobe(),
        .lt_active(1'b0), .lt_mode(2'd0), .emif_br_clk(1'b0), .emif_br_reset(1'b0),
        .emif_rd_addr(), .emif_rd_read(), .emif_rd_rdata(256'd0), .emif_rd_waitrequest(1'b0),
        .emif_rd_readdatavalid(1'b0), .emif_rd_burstcount(),
        .emif_wr_addr(), .emif_wr_write(), .emif_wr_wdata(), .emif_wr_waitrequest(1'b0), .emif_wr_burstcount()
    );

    always @(posedge pclk_out) begin
        rgb <= converted;
        hs <= out_hs;
        vs <= out_vs;
        de <= out_de;
    end

    for (genvar lane=0; lane<3; lane++) begin : reference_encoding
        tmds_channel #(.CN(lane)) encoder (
            .clk_pixel(pclk_out), .video_data(rgb[lane*8+:8]), .data_island_data(4'd0),
            .control_data(lane == 0 ? {vs, hs} : 2'd0), .mode(de ? 3'd1 : 3'd0),
            .tmds(tmds[lane*10+:10])
        );
    end
endmodule
