// Neo Auto Tune. One request per active frame. Green, after sample selection.
// Eight spatial bins share a local simple dual-port M9K. During capture
// the read port follows x. Once frozen the controller owns the read port.
module neo_tune(
    input cap_clk, cpu_clk, reset_n, valid, source_ok,
    input [10:0] x,y,
    input [11:0] width,
    input [10:0] height,
    input [7:0] green,
    input enable, request,
    input [1:0] tap,
    input [2:0] index,
    input [31:0] meter,
    output [31:0] result
);
// Private measurement path only. Tap is held from before arming to the
// end of a capture. Align all three raw ADC clocks with the selected pixel.
// Tap 0 = displayed pixel, 1 = previous ADC clock, 2 = following ADC clock.
reg [1:0] tap0, tap1;
reg [7:0] previous, center, pixel_green;
reg [10:0] x0, y0, px, py;
reg valid0, pixel_valid;
always @(posedge cap_clk) begin
    tap0 <= tap;
    tap1 <= tap0;
    previous <= center;
    center <= green;
    pixel_green <= tap1 == 1 ? previous : tap1 == 2 ? green : center;
    x0 <= x;
    y0 <= y;
    valid0 <= valid;
    px <= x0;
    py <= y0;
    pixel_valid <= valid0;
end

reg req0,req1,ok0,ok1;
reg running, finished, failed;
reg [8:0] next_x, next_y;
reg [63:0] history;
reg [8:0] pair_sum;
reg [7:0] mid,delta;
reg [2:0] take, last;
(* ramstyle = "M9K, no_rw_check" *) reg [21:0] sums [0:7];
reg [21:0] ram_q, prev, subtotal;
reg [2:0] wr0,wr1,wr2, index0,index1,tag;
reg zero0,zero1;
reg frozen, edge_ok, edge_delayed;
wire [7:0] mean = pair_sum[8:1];
wire first = (px==0 && py==0);
// Use the checked local position for boundaries. This keeps the external
// coordinate bus off the vertical counter enable path.
wire eol = (next_x==319 && width==320) || (next_x==383 && width==384);
wire eof = eol && ({2'b0,next_y}+11'd1 == height);
wire legal = (width==320 || width==384) && height>=200 && height<=288;
wire sample = pixel_valid && (running || (first && !finished && !failed && last==0));
// No simultaneous read/write of a live bin: valid revisits are 8+ clocks
// apart. Overwrite all bins once on the first row instead of clearing RAM.
always @(posedge cap_clk) begin
    index0 <= index;
    index1 <= index0;
    tag <= index1;
    ram_q <= sums[finished ? index1 : px[2:0]];
    prev <= ram_q;
    wr0 <= px[2:0];
    wr1 <= wr0;
    zero0 <= (px<8 && py==0);
    zero1 <= zero0;
    // Register the adder separately from the M9K input register at 165 MHz.
    wr2 <= wr1;
    subtotal <= zero1 ? 22'd0 : prev+((edge_delayed && delta>32) ? {14'b0,delta} : 22'd0);
    if (take[2] && req1) sums[wr2] <= subtotal;
end
always @(posedge cap_clk or negedge reset_n)
    if (!reset_n) begin req0<=0; req1<=0; ok0<=0; ok1<=0; end
    else begin req0<=request; req1<=req0; ok0<=source_ok; ok1<=ok0; end

// Pipeline the arithmetic for the 165 MHz input constraint. Ignore the first
// eight positions of each row. Slots 0..7 are still advanced for those pixels.
always @(posedge cap_clk) begin
    if (sample) begin
        history <= {history[55:0],pixel_green};
        pair_sum <= {1'b0,history[63:56]} + {1'b0,pixel_green};
        mid <= history[31:24];
    end
    delta <= mid >= mean ? mid-mean : mean-mid;
end
always @(posedge cap_clk or negedge reset_n) begin
    if (!reset_n) begin
        running<=0; finished<=0; failed<=0; next_x<=0; next_y<=0;
        take<=0; last<=0; edge_ok<=0; edge_delayed<=0;
        frozen<=0;
    end else if (!req1) begin
        running<=0; finished<=0; failed<=0;
        next_x<=0; next_y<=0;
        take<=0; last<=0; edge_ok<=0; edge_delayed<=0;
        frozen<=0;
    end else begin
        if (!ok1 || !legal) failed<=1;
        take <= {take[1:0],sample};
        last <= {last[1:0],sample && eof};
        if (pixel_valid && running && eol) next_y <= next_y+1'b1;
        if (sample) begin
            if (px != {2'b0,next_x} || py != {2'b0,next_y}) failed<=1;
            next_x <= eol ? 9'd0 : next_x+1'b1;
            running <= !eof;
            edge_ok <= (px>=8);
        end
        edge_delayed <= edge_ok;
        frozen<=finished;
        if (last[2]) finished<=1;
    end
end

// Bundled data CDC. Sums are held until software releases the request.
// Wait for synchronized completion before consuming any indexed word.
// Tag and payload are sampled together. CPU holds index until it reads
// two consecutive matching echoes (including the ready bits).
reg [27:0] reply0,reply1;
always @(posedge cpu_clk or negedge reset_n)
    if (!reset_n) begin reply0<=0; reply1<=0; end
    else begin reply0<={req1,failed,frozen,tag,ram_q}; reply1<=reply0; end
assign result = enable ? {1'b0,reply1[27:25],3'd0,reply1[24:0]} : meter;
endmodule
