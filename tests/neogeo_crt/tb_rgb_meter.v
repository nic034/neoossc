// SPDX-License-Identifier: GPL-3.0-or-later
// Test mailbox, frame accumulation, blanking, flags and loss of sync.
`timescale 1ns/1ps
module tb_rgb_meter;
    reg cap=0, cpu=0, reset_n=0, sync=0, valid=0, frame=0;
    reg [7:0] r=0,g=0,b=0;
    wire [31:0] result;
    always #3 cap=~cap;
    always #11 cpu=~cpu;
    neogeo_rgb_meter dut(.cap_clk(cap),.cpu_clk(cpu),.reset_n(reset_n),
        .sample_valid(valid),.frame_start(frame),.r(r),.g(g),.b(b),
        .sync_cpu(sync),.result(result));
    task pulse_frame;
        begin @(negedge cap); frame=1; valid=0;
              @(negedge cap); frame=0; end
    endtask
    task sample;
        input [7:0] ri,gi,bi;
        input en;
        begin @(negedge cap); r=ri;g=gi;b=bi;valid=en;
              @(negedge cap); valid=0; end
    endtask
    initial begin
        #50; reset_n=1; sync=1; #50;
        pulse_frame();
        sample(20,10,0,1);
        sample(200,50,255,1);
        sample(0,255,0,0); // blanking must not affect swings
        pulse_frame();
        #250;
        if (result !== {1'b1,4'b0,3'b001,8'd180,8'd40,8'd255})
            $fatal(1,"first snapshot %h", result);
        sample(90,80,70,1); sample(90,80,70,1); pulse_frame();
        #250;
        if (result !== 32'h80000000) $fatal(1,"constant snapshot %h",result);
        sync=0; #100;
        if (result[31] !== 0) $fatal(1,"stale validity");
        sync=1; #50; pulse_frame(); sample(2,4,6,1);
        sample(3,8,12,1); pulse_frame(); #250;
        if (result !== 32'h80010406) $fatal(1,"relock snapshot %h",result);
        $display("PASS rgb meter capture and CDC mailbox functional simulation");
        $finish;
    end
endmodule
