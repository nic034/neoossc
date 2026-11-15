`timescale 1ns/1ps
module neoossc_adc_tb;
  localparam integer HTOTAL = 384;
  localparam integer VTOTAL = 264;
  localparam integer TOTAL = 304128;
  localparam real PIXEL_HALF_NS = 83.333333333;
  reg PCLK_i=0, CLK_MEAS_i=0, reset_n=0;
  reg [11:0] hx=0;
  reg [10:0] vy=0;
  integer sampled=0, captured=0, fd, timing_fd;
  wire [7:0] R_i=hx[7:0], G_i=vy[7:0], B_i=hx[7:0]^vy[7:0];
  wire HS_i=(hx >= 28);
  wire VS_i=(vy >= 3);
  wire DE_i=(hx >= 64 && hx < 384 && vy >= 20 && vy < 244);
  wire [7:0] R_o,G_o,B_o;
  wire HSYNC_o,VSYNC_o,DE_o,FID_o,interlace_flag,datavalid_o;
  wire [10:0] xpos_o,ypos_o,vtotal;
  wire frame_change,sof_scaler,sync_active;
  wire [19:0] pcnt_field;
  wire [7:0] hsync_width;
  wire [31:0] hv_in_config=32'h1c140180;
  wire [31:0] hv_in_config2=32'h0e02101c;
  wire [31:0] hv_in_config3=32'h00000013;
  always #(PIXEL_HALF_NS) PCLK_i=~PCLK_i;
  always #18.518518519 CLK_MEAS_i=~CLK_MEAS_i; // 27 MHz reference
  tvp7002_frontend dut (
    .PCLK_i(PCLK_i), .CLK_MEAS_i(CLK_MEAS_i), .reset_n(reset_n),
    .R_i(R_i), .G_i(G_i), .B_i(B_i),
    .HS_i(HS_i), .VS_i(VS_i), .HSYNC_i(HS_i), .VSYNC_i(VS_i),
    .DE_i(DE_i), .FID_i(1'b0), .sogref_update_i(1'b0), .vsync_i_type(1'b0),
    .hv_in_config(hv_in_config), .hv_in_config2(hv_in_config2), .hv_in_config3(hv_in_config3), .misc_config(32'b0),
    .R_o(R_o), .G_o(G_o), .B_o(B_o), .HSYNC_o(HSYNC_o), .VSYNC_o(VSYNC_o),
    .DE_o(DE_o), .FID_o(FID_o), .interlace_flag(interlace_flag),
    .datavalid_o(datavalid_o), .xpos_o(xpos_o), .ypos_o(ypos_o),
    .vtotal(vtotal), .frame_change(frame_change), .sof_scaler(sof_scaler),
    .pcnt_field(pcnt_field), .hsync_width(hsync_width), .sync_active(sync_active)
  );
  initial begin
    $dumpfile("frontend.vcd");
    $dumpvars(0,neoossc_adc_tb.PCLK_i,neoossc_adc_tb.R_o,neoossc_adc_tb.G_o,
                 neoossc_adc_tb.B_o,neoossc_adc_tb.HSYNC_o,neoossc_adc_tb.VSYNC_o,
                 neoossc_adc_tb.DE_o,neoossc_adc_tb.datavalid_o,
                 neoossc_adc_tb.xpos_o,neoossc_adc_tb.ypos_o);
    $dumpoff;
    wait(sampled >= TOTAL-HTOTAL*VTOTAL);
    $dumpon;
  end
  initial begin
    timing_fd=$fopen("rtl_timing.csv","w");
    if (timing_fd==0) $fatal(1,"Cannot open timing trace");
    $fdisplay(timing_fd,"cycle,hs,vs,de,valid,vtotal");
    fd=$fopen("rtl_output.csv","w");
    if (fd==0) $fatal(1,"Cannot open output trace");
    $fdisplay(fd,"cycle,x,y,r,g,b,de,hs,vs");
    repeat(12) @(negedge PCLK_i);
    reset_n=1'b1;
    wait (sampled >= TOTAL);
    $fclose(fd);
    $fclose(timing_fd);
    $display("NEOOSSC_RTL_DONE sampled=%0d captured=%0d lock=%b vtotal=%0d",sampled,captured,sync_active,vtotal);
    $finish;
  end
  always @(posedge PCLK_i) begin
    if (!reset_n) begin
      hx<=0; vy<=0; sampled<=0; captured<=0;
    end else begin
      $fdisplay(timing_fd,"%0d,%0d,%0d,%0d,%0d,%0d",sampled,HSYNC_o,VSYNC_o,DE_o,datavalid_o,vtotal);
      sampled <= sampled+1;
      if (DE_o === 1'b1 && datavalid_o === 1'b1 &&
          (^({R_o,G_o,B_o,xpos_o,ypos_o}) !== 1'bx) && captured < 230000) begin
        $fdisplay(fd,"%0d,%0d,%0d,%0d,%0d,%0d,1,%0d,%0d",
                  sampled,xpos_o,ypos_o,R_o,G_o,B_o,HSYNC_o,VSYNC_o);
        captured <= captured+1;
      end
      if (hx==HTOTAL-1) begin
        hx<=0;
        if (vy==VTOTAL-1) vy<=0;
        else vy<=vy+1;
      end else hx<=hx+1;
    end
  end
endmodule
