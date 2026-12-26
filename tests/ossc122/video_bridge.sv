// SPDX-License-Identifier: GPL-3.0-or-later
// Digital test bridge from TVP samples to the registered HDMI transmitter pins.
module video_bridge #(
    parameter bit BOARD_RGBS = 0,
    parameter bit FORCE_PROGRESSIVE = 0,
    parameter bit TEST_FRAME_REFERENCE = 0
) (
    input pclk_in, pclk_out, clk27, reset_n,
    input tvp_hs, tvp_vs, tvp_sog, aes_wide, aes_pal, test_frame_reference,
    input [23:0] tvp_rgb,
    input [31:0] h_in, v_in, ext_in, h_out, v_out, ext_out,
    input [31:0] xy, crop, misc, sl, sl2, sl3,
    output sync, interlaced, wide_locked, cap_hs, frame_change, resync, source_even,
    output [10:0] input_lines,
    output [19:0] field_clocks,
    output reg hs, vs, de,
    output reg [23:0] rgb,
    output [29:0] tmds
);
    wire [23:0] captured, converted;
    wire cap_vs, cap_de, fid, valid;
    wire out_hs, out_vs, out_de, out_clk;
    wire [10:0] x_in, y_in;
    wire [23:0] input_rgb;
    wire input_h, input_v, measure_h, measure_v, sog_update;
    if (BOARD_RGBS) begin : rgb_input
        // The OSSC 1.8 selects TVP_SOG_i. Replicate the register depths
        // from rtl/ossc.v in the capture clock and the fixed 27 MHz domain.
        reg [23:0] rgb_d;
        reg h_d, v_d1, v_d2, sog_d1, sog_d2, sog_previous;
        reg sog_m1, sog_m2, v_m1, v_m2;
        always @(posedge pclk_in) begin
            rgb_d <= tvp_rgb;
            h_d <= tvp_hs;
            {v_d2, v_d1} <= {v_d1, tvp_vs};
            {sog_previous, sog_d2, sog_d1} <= {sog_d2, sog_d1, tvp_sog};
        end
        always @(posedge clk27) begin
            {sog_m2, sog_m1} <= {sog_m1, tvp_sog};
            {v_m2, v_m1} <= {v_m1, tvp_vs};
        end
        assign {input_rgb, input_h, input_v} = {rgb_d, h_d, v_d2};
        assign {measure_h, measure_v} = {sog_m2, v_m2};
        assign sog_update = sog_previous & ~sog_d2;
    end else begin : direct_input
        assign {input_rgb, input_h, input_v} = {tvp_rgb, tvp_hs, tvp_vs};
        assign {measure_h, measure_v} = {tvp_hs, tvp_vs};
        assign sog_update = 1'b0;
    end

    tvp7002_frontend frontend (
        .PCLK_i(pclk_in), .CLK_MEAS_i(clk27), .reset_n(reset_n),
        .R_i(input_rgb[23:16]), .G_i(input_rgb[15:8]), .B_i(input_rgb[7:0]),
        .HS_i(input_h), .VS_i(input_v), .HSYNC_i(measure_h), .VSYNC_i(measure_v),
        .DE_i(1'b0), .FID_i(1'b0), .sogref_update_i(sog_update), .vsync_i_type(!BOARD_RGBS),
        .hv_in_config(h_in), .hv_in_config2(v_in), .hv_in_config3(ext_in),
        .misc_config(BOARD_RGBS ? {aes_wide, aes_pal, 1'b0, misc[28:0]} : misc),
        .R_o(captured[23:16]), .G_o(captured[15:8]), .B_o(captured[7:0]),
        .HSYNC_o(cap_hs), .VSYNC_o(cap_vs), .DE_o(cap_de), .FID_o(fid),
        .interlace_flag(interlaced), .datavalid_o(valid), .xpos_o(x_in), .ypos_o(y_in),
        .vtotal(input_lines), .frame_change(frame_change), .sof_scaler(),
        .pcnt_field(field_clocks), .hsync_width(), .sync_active(sync)
`ifdef NEOOSSC_STOCK122
        , .lumacode_data(32'd0), .lumacode_addr(), .lumacode_rden()
`else
        , .rgb_meter_o(),
        .wide_sync_locked(wide_locked), .wide_sync_recovered()
`endif
    );
`ifdef NEOOSSC_STOCK122
    assign wide_locked = 1'b0;
`endif

`ifdef NEOOSSC_STOCK122
    localparam bit PROGRESSIVE = FORCE_PROGRESSIVE;
`else
    localparam bit PROGRESSIVE = FORCE_PROGRESSIVE || BOARD_RGBS;
`endif
    scanconverter #(.EMIF_ENABLE(0), .NUM_LINE_BUFFERS(BOARD_RGBS ? 2 : 32)) converter (
        .PCLK_CAP_i(pclk_in), .PCLK_OUT_i(pclk_out), .reset_n(reset_n),
        .R_i(captured[23:16]), .G_i(captured[15:8]), .B_i(captured[7:0]),
        .HSYNC_i(cap_hs), .VSYNC_i(cap_vs), .DE_i(cap_de),
`ifdef NEOOSSC_STOCK122
        .FID_i(PROGRESSIVE ? 1'b1 : fid), .interlaced_in_i(!PROGRESSIVE && interlaced),
        .lt_active(1'b0), .lt_mode(2'd0),
`endif
        .datavalid_i(valid), .frame_change_i(TEST_FRAME_REFERENCE ? test_frame_reference : frame_change),
        .xpos_i(x_in), .ypos_i(y_in), .h_in_active(h_in[23:12]),
        .hv_out_config(h_out), .hv_out_config2({v_out[31] & !PROGRESSIVE, v_out[30:0]}), .hv_out_config3(ext_out),
        .xy_out_config(xy), .xy_out_config2(crop), .misc_config(misc),
        .sl_config(sl), .sl_config2(sl2), .sl_config3(sl3),
        .testpattern_enable(1'b0), .lb_enable(1'b1), .ext_sync_mode(1'b0),
        .ext_frame_change_i(1'b0), .ext_R_i(8'd0), .ext_G_i(8'd0), .ext_B_i(8'd0),
        .PCLK_o(out_clk), .R_o(converted[23:16]), .G_o(converted[15:8]), .B_o(converted[7:0]),
        .HSYNC_o(out_hs), .VSYNC_o(out_vs), .DE_o(out_de), .xpos_o(), .ypos_o(),
        .x_ctr_shmask(), .y_ctr_shmask(), .shmask_data(11'd0), .resync_strobe(resync),
        .emif_br_clk(1'b0), .emif_br_reset(1'b0),
        .emif_rd_addr(), .emif_rd_read(), .emif_rd_rdata(256'd0), .emif_rd_waitrequest(1'b0),
        .emif_rd_readdatavalid(1'b0), .emif_rd_burstcount(),
        .emif_wr_addr(), .emif_wr_write(), .emif_wr_wdata(), .emif_wr_waitrequest(1'b0), .emif_wr_burstcount()
    );
`ifdef NEOOSSC_STOCK122
    assign source_even = converter.src_fid == 1'b0;
`else
    assign source_even = 1'b0;
`endif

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
