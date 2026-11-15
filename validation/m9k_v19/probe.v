module probe(input clk,input [10:0] addr,input [3:0] data,input we,input [5:0] bank,output [3:0] q);
wire [3:0] q0;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem00.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram00(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd0),.q_a(q0));
wire [3:0] q1;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem01.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram01(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd1),.q_a(q1));
wire [3:0] q2;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem02.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram02(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd2),.q_a(q2));
wire [3:0] q3;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem03.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram03(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd3),.q_a(q3));
wire [3:0] q4;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem04.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram04(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd4),.q_a(q4));
wire [3:0] q5;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem05.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram05(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd5),.q_a(q5));
wire [3:0] q6;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem06.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram06(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd6),.q_a(q6));
wire [3:0] q7;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem07.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram07(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd7),.q_a(q7));
wire [3:0] q8;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem08.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram08(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd8),.q_a(q8));
wire [3:0] q9;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem09.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram09(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd9),.q_a(q9));
wire [3:0] q10;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem10.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram10(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd10),.q_a(q10));
wire [3:0] q11;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem11.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram11(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd11),.q_a(q11));
wire [3:0] q12;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem12.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram12(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd12),.q_a(q12));
wire [3:0] q13;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem13.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram13(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd13),.q_a(q13));
wire [3:0] q14;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem14.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram14(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd14),.q_a(q14));
wire [3:0] q15;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem15.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram15(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd15),.q_a(q15));
wire [3:0] q16;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem16.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram16(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd16),.q_a(q16));
wire [3:0] q17;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem17.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram17(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd17),.q_a(q17));
wire [3:0] q18;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem18.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram18(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd18),.q_a(q18));
wire [3:0] q19;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem19.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram19(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd19),.q_a(q19));
wire [3:0] q20;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem20.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram20(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd20),.q_a(q20));
wire [3:0] q21;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem21.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram21(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd21),.q_a(q21));
wire [3:0] q22;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem22.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram22(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd22),.q_a(q22));
wire [3:0] q23;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem23.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram23(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd23),.q_a(q23));
wire [3:0] q24;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem24.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram24(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd24),.q_a(q24));
wire [3:0] q25;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem25.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram25(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd25),.q_a(q25));
wire [3:0] q26;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem26.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram26(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd26),.q_a(q26));
wire [3:0] q27;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem27.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram27(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd27),.q_a(q27));
wire [3:0] q28;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem28.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram28(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd28),.q_a(q28));
wire [3:0] q29;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem29.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram29(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd29),.q_a(q29));
wire [3:0] q30;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem30.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram30(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd30),.q_a(q30));
wire [3:0] q31;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem31.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram31(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd31),.q_a(q31));
wire [3:0] q32;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem32.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram32(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd32),.q_a(q32));
wire [3:0] q33;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem33.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram33(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd33),.q_a(q33));
wire [3:0] q34;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem34.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram34(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd34),.q_a(q34));
wire [3:0] q35;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem35.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram35(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd35),.q_a(q35));
wire [3:0] q36;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem36.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram36(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd36),.q_a(q36));
wire [3:0] q37;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem37.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram37(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd37),.q_a(q37));
wire [3:0] q38;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem38.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram38(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd38),.q_a(q38));
wire [3:0] q39;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem39.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram39(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd39),.q_a(q39));
wire [3:0] q40;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem40.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram40(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd40),.q_a(q40));
wire [3:0] q41;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem41.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram41(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd41),.q_a(q41));
wire [3:0] q42;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem42.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram42(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd42),.q_a(q42));
wire [3:0] q43;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem43.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram43(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd43),.q_a(q43));
wire [3:0] q44;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem44.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram44(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd44),.q_a(q44));
wire [3:0] q45;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem45.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram45(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd45),.q_a(q45));
wire [3:0] q46;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem46.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram46(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd46),.q_a(q46));
wire [3:0] q47;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem47.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram47(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd47),.q_a(q47));
wire [3:0] q48;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem48.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram48(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd48),.q_a(q48));
wire [3:0] q49;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem49.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram49(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd49),.q_a(q49));
wire [3:0] q50;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem50.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram50(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd50),.q_a(q50));
wire [3:0] q51;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem51.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram51(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd51),.q_a(q51));
wire [3:0] q52;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem52.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram52(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd52),.q_a(q52));
wire [3:0] q53;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem53.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram53(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd53),.q_a(q53));
wire [3:0] q54;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem54.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram54(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd54),.q_a(q54));
wire [3:0] q55;
altsyncram #(.operation_mode("SINGLE_PORT"),.width_a(4),.widthad_a(11),
.numwords_a(2048),.maximum_depth(2048),.ram_block_type("M9K"),
.init_file("mem55.mif"),.outdata_reg_a("UNREGISTERED"),
.clock_enable_input_a("BYPASS"),.clock_enable_output_a("BYPASS"),
.intended_device_family("Cyclone IV E"))
ram55(.clock0(clk),.address_a(addr),.data_a(data),.wren_a(we && bank==6'd55),.q_a(q55));
assign q = q0 ^ q1 ^ q2 ^ q3 ^ q4 ^ q5 ^ q6 ^ q7 ^ q8 ^ q9 ^ q10 ^ q11 ^ q12 ^ q13 ^ q14 ^ q15 ^ q16 ^ q17 ^ q18 ^ q19 ^ q20 ^ q21 ^ q22 ^ q23 ^ q24 ^ q25 ^ q26 ^ q27 ^ q28 ^ q29 ^ q30 ^ q31 ^ q32 ^ q33 ^ q34 ^ q35 ^ q36 ^ q37 ^ q38 ^ q39 ^ q40 ^ q41 ^ q42 ^ q43 ^ q44 ^ q45 ^ q46 ^ q47 ^ q48 ^ q49 ^ q50 ^ q51 ^ q52 ^ q53 ^ q54 ^ q55;
endmodule
