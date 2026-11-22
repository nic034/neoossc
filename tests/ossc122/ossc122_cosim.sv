// SPDX-License-Identifier: GPL-3.0-or-later
module ossc122_cosim (
    input clk27, reset_n, pclk_cap, pclk_out,
    input [23:0] tvp_rgb,
    input tvp_hs, tvp_vs,
    input preview_enable, tmds_armed,
    output instr_read, ext_read, ext_write,
    output [31:0] instr_addr, data_addr, data_wdata,
    output [3:0] data_be,
    input instr_valid, ext_rvalid, ext_wvalid,
    input [31:0] instr_rdata, ext_rdata,
    output sc_read, sc_write,
    output [31:0] sc_rdata, sys_ctrl,
    output [31:0] fe_status, fe_status2, hv_in, hv_out, hv_out2, hv_out3,
    output [23:0] parallel_rgb,
    output [23:0] preview_rgb,
    output preview_osd,
    output parallel_hs, parallel_vs, parallel_de,
    output [11:0] out_x,
    output [10:0] out_y,
    output lb_write,
    output [29:0] tmds_ref
);
    wire cpu_read, cpu_write;
    wire select_sc = (data_addr[31:12] == 20'h22);
    assign sc_read = select_sc && cpu_read;
    assign sc_write = select_sc && cpu_write;
    assign ext_read = !select_sc && cpu_read;
    assign ext_write = !select_sc && cpu_write;

    reg sc_readvalid, sc_writevalid;
    reg [31:0] sc_response, pio;
    assign sys_ctrl = pio;
    always @(posedge clk27) begin
        if (!reset_n) begin
            sc_readvalid <= 1'b0;
            sc_writevalid <= 1'b0;
            sc_response <= '0;
            pio <= '0;
        end else begin
            sc_readvalid <= sc_read;
            sc_writevalid <= sc_write;
            if (sc_read) sc_response <= sc_rdata;
            if (ext_write && data_addr == 32'h000210e0)
                for (integer i = 0; i < 4; i = i + 1)
                    if (data_be[i]) pio[i*8 +: 8] <= data_wdata[i*8 +: 8];
        end
    end

    ibex_integration cpu (
        .clk_i(clk27), .rst_ni(reset_n), .po_rst_ni(reset_n), .boot_addr_i(32'h02050000),
        .bus_instr_read(instr_read), .bus_instr_busy(1'b0), .bus_instr_rvalid(instr_valid),
        .bus_instr_addr(instr_addr), .bus_instr_rdata(instr_rdata),
        .bus_data_read(cpu_read), .bus_data_busy(1'b0),
        .bus_data_rvalid(sc_readvalid | ext_rvalid), .bus_data_addr(data_addr),
        .bus_data_write(cpu_write), .bus_data_be(data_be),
        .bus_data_rdata(sc_readvalid ? sc_response : ext_rdata), .bus_data_wdata(data_wdata),
        .bus_data_resp(2'b00), .bus_data_wrespvalid(sc_writevalid | ext_wvalid),
        .irq_software_i(1'b0), .irq_timer_i(1'b0), .irq_external_i(1'b0),
        .irq_fast_i(15'd0), .irq_nm_i(1'b0), .core_sleep_o(),
        .dm_avalon_s_writedata(32'd0), .dm_avalon_s_readdata(), .dm_avalon_s_address(12'd0),
        .dm_avalon_s_byteenable(4'd0), .dm_avalon_s_write(1'b0), .dm_avalon_s_read(1'b0),
        .dbgreg_avalon_s_writedata(32'd0), .dbgreg_avalon_s_readdata(),
        .dbgreg_avalon_s_address(10'd0), .dbgreg_avalon_s_byteenable(4'd0),
        .dbgreg_avalon_s_write(1'b0), .dbgreg_avalon_s_read(1'b0), .dbgreg_avalon_s_chipselect(1'b0),
        .dbgreg_avalon_s_readdatavalid(), .dbgreg_avalon_s_writeresponsevalid(),
        .dbgreg_avalon_s_response(), .dbgreg_avalon_s_waitrequest_n(),
        .ndmreset_o(), .ndmreset_ack_i(1'b0)
    );

    // Stock board input register and synchronizers for the selected SOG input.
    reg [23:0] rx_rgb;
    reg rx_hs, h1, h2, h_prev, v1, v2, h_meas1, h_meas2, v_meas1, v_meas2;
    always @(posedge pclk_cap) begin
        rx_rgb <= tvp_rgb;
        rx_hs <= tvp_hs;
        {h_prev,h2,h1} <= {h2,h1,tvp_hs};
        {v2,v1} <= {v1,tvp_vs};
    end
    always @(posedge clk27) begin
        {h_meas2,h_meas1} <= {h_meas1,tvp_hs};
        {v_meas2,v_meas1} <= {v_meas1,tvp_vs};
    end

    wire [31:0] hv_in2, hv_in3, xy, xy2, misc, sl, sl2, sl3, lumacode;
    wire [7:0] lc_addr, fe_hwidth;
    wire lc_enable, fe_hs, fe_vs, fe_de, fe_fid, fe_ilace, fe_sync, fe_valid, fe_change;
    wire [10:0] fe_x, fe_y, fe_vtotal;
    wire [19:0] fe_period;
    wire [23:0] fe_rgb, sc_rgb;
    wire [3:0] mask_x, mask_y;
    wire [10:0] mask_data;
    wire [11:0] sc_x;
    wire [10:0] sc_y;
    wire sc_hs, sc_vs, sc_de;

    assign fe_status = {19'd0, fe_sync, fe_ilace, fe_vtotal};
    assign fe_status2 = {4'd0, fe_hwidth, fe_period};
    sc_config_top config_mmio (
        .clk_i(clk27), .rst_i(!reset_n), .avalon_s_writedata(data_wdata),
        .avalon_s_readdata(sc_rdata), .avalon_s_address(data_addr[11:2]),
        .avalon_s_byteenable(data_be), .avalon_s_write(cpu_write),
        .avalon_s_read(cpu_read), .avalon_s_chipselect(select_sc), .avalon_s_waitrequest_n(),
        .fe_status_i(fe_status), .fe_status2_i(fe_status2), .lt_status_i(32'd0),
        .hv_in_config_o(hv_in), .hv_in_config2_o(hv_in2), .hv_in_config3_o(hv_in3),
        .hv_out_config_o(hv_out), .hv_out_config2_o(hv_out2), .hv_out_config3_o(hv_out3),
        .xy_out_config_o(xy), .xy_out_config2_o(xy2), .misc_config_o(misc),
        .sl_config_o(sl), .sl_config2_o(sl2), .sl_config3_o(sl3),
        .vclk(pclk_out), .shmask_xpos(mask_x), .shmask_ypos(mask_y), .shmask_data(mask_data),
        .lumacode_clk_i(pclk_cap), .lumacode_addr_i(lc_addr),
        .lumacode_rden_i(lc_enable), .lumacode_data_o(lumacode)
    );

    tvp7002_frontend frontend (
        .PCLK_i(pclk_cap), .CLK_MEAS_i(clk27), .reset_n(reset_n),
        .R_i(rx_rgb[23:16]), .G_i(rx_rgb[15:8]), .B_i(rx_rgb[7:0]), .HS_i(rx_hs), .VS_i(v2),
        .HSYNC_i(h_meas2), .VSYNC_i(v_meas2), .DE_i(1'b0), .FID_i(1'b0),
        .sogref_update_i(h_prev & !h2), .vsync_i_type(pio[10]),
        .hv_in_config(hv_in), .hv_in_config2(hv_in2), .hv_in_config3(hv_in3),
        .misc_config(misc), .lumacode_data(lumacode),
        .R_o(fe_rgb[23:16]), .G_o(fe_rgb[15:8]), .B_o(fe_rgb[7:0]),
        .HSYNC_o(fe_hs), .VSYNC_o(fe_vs), .DE_o(fe_de), .FID_o(fe_fid),
        .interlace_flag(fe_ilace), .datavalid_o(fe_valid), .xpos_o(fe_x), .ypos_o(fe_y),
        .vtotal(fe_vtotal), .frame_change(fe_change), .sof_scaler(),
        .pcnt_field(fe_period), .hsync_width(fe_hwidth), .sync_active(fe_sync),
        .lumacode_addr(lc_addr), .lumacode_rden(lc_enable)
    );

    scanconverter #(.EMIF_ENABLE(0), .NUM_LINE_BUFFERS(2)) video (
        .PCLK_CAP_i(pclk_cap), .PCLK_OUT_i(pclk_out), .reset_n(pio[0]),
        .R_i(fe_rgb[23:16]), .G_i(fe_rgb[15:8]), .B_i(fe_rgb[7:0]),
        .HSYNC_i(fe_hs), .VSYNC_i(fe_vs), .DE_i(fe_de), .FID_i(fe_fid), .datavalid_i(fe_valid),
        .interlaced_in_i(fe_ilace), .frame_change_i(fe_change), .xpos_i(fe_x), .ypos_i(fe_y),
        .h_in_active(hv_in[23:12]), .hv_out_config(hv_out), .hv_out_config2(hv_out2),
        .hv_out_config3(hv_out3), .xy_out_config(xy), .xy_out_config2(xy2), .misc_config(misc),
        .sl_config(sl), .sl_config2(sl2), .sl_config3(sl3), .testpattern_enable(!pio[1]),
        .lb_enable(pio[1]), .ext_sync_mode(1'b0), .ext_frame_change_i(1'b0),
        .ext_R_i(8'd0), .ext_G_i(8'd0), .ext_B_i(8'd0),
        .PCLK_o(), .R_o(sc_rgb[23:16]), .G_o(sc_rgb[15:8]), .B_o(sc_rgb[7:0]),
        .HSYNC_o(sc_hs), .VSYNC_o(sc_vs), .DE_o(sc_de), .xpos_o(sc_x), .ypos_o(sc_y),
        .x_ctr_shmask(mask_x), .y_ctr_shmask(mask_y), .shmask_data({1'b0, mask_data}),
        .resync_strobe(), .lt_active(1'b0), .lt_mode(2'd0),
        .emif_br_clk(1'b0), .emif_br_reset(1'b0), .emif_rd_addr(), .emif_rd_read(),
        .emif_rd_rdata(256'd0), .emif_rd_waitrequest(1'b0), .emif_rd_readdatavalid(1'b0),
        .emif_rd_burstcount(), .emif_wr_addr(), .emif_wr_write(), .emif_wr_wdata(),
        .emif_wr_waitrequest(1'b0), .emif_wr_burstcount()
    );
    assign lb_write = video.linebuf_top_inst.genblk1.linebuf_wren;
    // Probe the pixel path before the board's OSD overlay and external IT6613.
    reg [23:0] out_rgb;
    reg out_hs, out_vs, out_de;
    reg [11:0] x;
    reg [10:0] y;
    always @(posedge pclk_out) begin
        {out_rgb, out_hs, out_vs, out_de, x, y} <= {sc_rgb, sc_hs, sc_vs, sc_de, sc_x, sc_y};
    end
    assign {parallel_rgb, parallel_hs, parallel_vs, parallel_de, out_x, out_y} =
           {out_rgb, out_hs, out_vs, out_de, x, y};

    wire osd_enable;
    wire [2:0] osd_color;
    reg [23:0] osd_rgb_d;
    reg osd_enable_d;
    osd_generator_top osd (
        .clk_i(clk27 & preview_enable), .rst_i(!reset_n),
        .avalon_s_writedata(data_wdata), .avalon_s_readdata(),
        .avalon_s_address(data_addr[9:2]), .avalon_s_byteenable(data_be),
        .avalon_s_write(cpu_write), .avalon_s_read(cpu_read),
        .avalon_s_chipselect(data_addr[31:10] == 22'h90), .avalon_s_waitrequest_n(),
        .vclk(pclk_out & preview_enable), .xpos(sc_x), .ypos(sc_y),
        .osd_enable(osd_enable), .osd_color(osd_color)
    );
    always @(posedge pclk_out) begin
        osd_enable_d <= preview_enable & osd_enable;
        osd_rgb_d <= {{8{osd_color[2]}}, {8{osd_color[1]}}, {8{osd_color[0]}}};
    end
    assign preview_rgb = osd_enable_d ? osd_rgb_d : out_rgb;
    assign preview_osd = osd_enable_d;

    // The reference encoder starts cleanly during blanking before the captured
    // line. Other pixels need no active symbols for the protocol comparison.
    wire encode_pixel = tmds_armed && sc_de;
    for (genvar lane = 0; lane < 3; lane = lane + 1) begin : tmds_video
        tmds_channel #(.CN(lane)) encoder (
            .clk_pixel(pclk_out), .video_data(encode_pixel ? sc_rgb[lane*8 +: 8] : 8'd0),
            .data_island_data(4'd0), .control_data(lane == 0 ? {sc_vs, sc_hs} : 2'd0),
            .mode(encode_pixel ? 3'd1 : 3'd0), .tmds(tmds_ref[lane*10 +: 10])
        );
    end
endmodule
