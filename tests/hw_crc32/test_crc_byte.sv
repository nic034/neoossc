`timescale 1ns/1ps
module crcbyte_tb;
  logic clk = 0;
  always #5 clk = ~clk;
  logic reset = 1;
  logic [2:0] address = 0;
  logic [31:0] writedata = 0;
  logic [3:0] byteenable = 0;
  logic write = 0;
  logic read = 0;
  logic chipselect = 1;
  wire [31:0] readdata;
  CRC_Component dut(.*);

  task automatic reset_crc;
    @(negedge clk);
    address = 0; write = 1; byteenable = 4'b1111;
    @(negedge clk);
    write = 0;
  endtask

  task automatic add_byte(input byte value);
    @(negedge clk);
    address = 1; writedata = {24'b0, value};
    byteenable = 4'b0001; write = 1;
    @(negedge clk);
    write = 0;
  endtask

  task automatic check_crc(input int length, input logic [31:0] expected);
    @(negedge clk);
    address = 4; read = 1;
    @(posedge clk);
    #1;
    if (readdata !== expected)
      $fatal(1, "CRC mismatch at %0d bytes: got %08x expected %08x", length, readdata, expected);
    @(negedge clk);
    read = 0;
  endtask

  int i;
  initial begin
    repeat (2) @(negedge clk);
    reset = 0;
    reset_crc();
    check_crc(0, 32'h00000000);
    for (i = 0; i < 513; ++i) begin
      add_byte(8'(((i * 73 + 19) ^ (i >> 2)) & 255));
      case (i + 1)
        1: check_crc(1, 32'h56bcae53);
        2: check_crc(2, 32'h42eb4eb2);
        3: check_crc(3, 32'h51938104);
        4: check_crc(4, 32'h928c776a);
        5: check_crc(5, 32'hb04d7e25);
        7: check_crc(7, 32'ha9b0cde6);
        9: check_crc(9, 32'hdf70f9ea);
        31: check_crc(31, 32'hc7715060);
        32: check_crc(32, 32'h41cc6140);
        33: check_crc(33, 32'h15948b58);
        255: check_crc(255, 32'h3d792a11);
        256: check_crc(256, 32'h7558b0c6);
        257: check_crc(257, 32'h5212d0f6);
        512: check_crc(512, 32'h74e68459);
        513: check_crc(513, 32'ha9c722a7);
      endcase
    end
    reset_crc();
    check_crc(0, 32'h00000000);
    $display("CRC byte engine matches zlib across boundaries and reset");
    $finish;
  end
endmodule
