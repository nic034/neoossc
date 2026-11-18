// Real upstream OSSC v1.12 TVP7002 frontend RTL smoke. This test runs the
// original module with deterministic *digital* inputs; it does not emulate
// the analog TVP7002 ADC, Quartus clock networks or the IT6613 TMDS PHY.
`timescale 1ns/1ps
module tb_tvp_frontend_rtl;
    reg pclk = 0, measure_clk = 0;
    always #5 pclk = ~pclk;
    always #2 measure_clk = ~measure_clk;
    reg [7:0] r=8'h34, g=8'h56, b=8'h78;
    reg hs=1, vs=1, hsync=1, vsync=1, de=0, fid=0;
    wire [7:0] ro,go,bo;
    wire hso,vso,deo,fido,valid;
    wire [10:0] xpos,ypos,vtotal;
    wire frame_change,sof_scaler,interlace_flag,sync_active;
    wire [19:0] pcnt_field;
    wire [7:0] hs_width,lumacode_addr;
    wire lumacode_rden;

    tvp7002_frontend dut(
        .PCLK_i(pclk), .CLK_MEAS_i(measure_clk), .reset_n(1'b1),
        .R_i(r), .G_i(g), .B_i(b),
        .HS_i(hs), .VS_i(vs), .HSYNC_i(hsync), .VSYNC_i(vsync),
        .DE_i(de), .FID_i(fid), .sogref_update_i(1'b0),
        .vsync_i_type(1'b0),
        .hv_in_config((32'd2 << 24) | (32'd6 << 12) | 32'd12),
        .hv_in_config2((32'd3 << 20) | 32'd1),
        .hv_in_config3((32'd1 << 4) | 32'd1),
        .misc_config(32'd0), .lumacode_data(32'd0),
        .R_o(ro), .G_o(go), .B_o(bo),
        .HSYNC_o(hso), .VSYNC_o(vso), .DE_o(deo),
        .FID_o(fido), .interlace_flag(interlace_flag),
        .datavalid_o(valid), .xpos_o(xpos), .ypos_o(ypos),
        .vtotal(vtotal), .frame_change(frame_change),
        .sof_scaler(sof_scaler), .pcnt_field(pcnt_field),
        .hsync_width(hs_width), .sync_active(sync_active),
        .lumacode_addr(lumacode_addr), .lumacode_rden(lumacode_rden)
    );

    integer cycles, de_seen, valid_seen;
    initial begin
        // The official RTL has no reset on its input H/V pixel counters:
        // only seed these exposed DFFs to make this isolated smoke reproducible.
        #1;
        dut.h_cnt = 0;
        dut.v_cnt = 2;
        dut.h_ctr = 0;
        dut.HS_i_prev = 1;
        dut.interlace_flag = 0;
        dut.fid_next_ctr = 0;
        dut.fid_next = 1;
        cycles=0; de_seen=0; valid_seen=0;
        repeat (28) begin
            @(negedge pclk);
            cycles=cycles+1;
            if (cycles > 7) begin
                if (ro !== 8'h34 || go !== 8'h56 || bo !== 8'h78)
                    $fatal(1, "RTL RGB pipeline corruption at cycle %0d", cycles);
            end
            if (deo === 1'b1) de_seen=de_seen+1;
            if (valid === 1'b1) valid_seen=valid_seen+1;
        end
        if (de_seen < 4)
            $fatal(1, "RTL frontend generated no expected DE window: %0d", de_seen);
        if (valid_seen < 10)
            $fatal(1, "RTL frontend datavalid missing: %0d", valid_seen);
        $display("TVP_FRONTEND_RTL_SMOKE_PASS rgb=345678 de=%0d valid=%0d; NOT_QUALIFIED",de_seen,valid_seen);
        $finish;
    end
endmodule
