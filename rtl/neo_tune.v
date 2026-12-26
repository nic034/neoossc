// Neo Auto Tune. One request per active frame. RGB, after sample selection.
// Eight spatial bins share a local simple dual-port M9K. During capture
// the read port follows x. Once frozen the controller owns the read port.
module neo_tune(
    input cap_clk, cpu_clk, reset_n, valid, source_ok,
    input [10:0] x,y,
    input [11:0] width,
    input [10:0] height,
    input [7:0] red, green, blue,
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
wire [23:0] rgb = {red,green,blue};
reg [23:0] previous, center, pixel, prior;
reg [10:0] x0, y0, px, py;
reg valid0, pixel_valid, first, line_first;
always @(posedge cap_clk) begin
    tap0 <= tap;
    tap1 <= tap0;
    previous <= center;
    center <= rgb;
    pixel <= tap1 == 1 ? previous : tap1 == 2 ? rgb : center;
    x0 <= x;
    y0 <= y;
    valid0 <= valid;
    px <= x0;
    py <= y0;
    pixel_valid <= valid0;
    line_first <= x0==0;
    first <= x0==0 && y0==0;
end

reg req0,req1,ok0,ok1;
reg running, finished, failed;
reg [8:0] next_x, next_y;
reg [5:0] take, last;
reg [8:0] dr,dg,db;
reg [7:0] ar,ag,ab;
reg [9:0] magnitude;
reg [6:0] energy;
reg [2:0] slot0,slot1,wr0,wr1,wr2,index0,index1,tag;
reg clear0,clear1,zero0,frozen;
reg start0,start1;
(* ramstyle = "M9K, no_rw_check" *) reg [21:0] sums [0:7];
reg [21:0] ram_q, prev, subtotal;
// Use the checked local position for boundaries. This keeps the external
// coordinate bus off the vertical counter enable path.
wire eol = (next_x==319 && width==320) || (next_x==383 && width==384);
wire eof = eol && ({2'b0,next_y}+11'd1 == height);
wire legal = (width==320 || width==384) && height>=200 && height<=288;
wire sample = pixel_valid && (running || (first && !finished && !failed && last==0));
// Four interleaved buckets per half-line. Each bucket receives at most
// 48*288 contributions of 121, safely inside the original 22-bit interface.
// The x=0 transition crosses blanking and contributes zero.
wire right_half = width==320 ? (px>=160) : (px>=192);
wire [2:0] slot = {right_half,px[1:0]};
wire first_group = (px<4) || (width==320 ? px[10:2]==40 : px[10:2]==48);
function [7:0] absolute;
    input [8:0] diff;
    begin absolute = diff[8] ? -diff[7:0] : diff[7:0]; end
endfunction
// Four-bit square by table. No additional DSP or full-frame storage.
function [6:0] weight;
    input [3:0] v;
    begin
        case (v)
            4'd0: weight=7'd0;
            4'd1: weight=7'd1;
            4'd2: weight=7'd4;
            4'd3: weight=7'd9;
            4'd4: weight=7'd16;
            4'd5: weight=7'd25;
            4'd6: weight=7'd36;
            4'd7: weight=7'd49;
            4'd8: weight=7'd64;
            4'd9: weight=7'd81;
            4'd10: weight=7'd100;
            4'd11: weight=7'd121;
            default: weight=0;
        endcase
    end
endfunction
always @(posedge cap_clk) begin
    // At x=0 energy is forced to zero. Track the previous valid pixel
    // independently of the capture state to shorten the RGB timing path.
    if (pixel_valid) prior <= pixel;
    dr <= {1'b0,pixel[23:16]} - {1'b0,prior[23:16]};
    dg <= {1'b0,pixel[15:8]}  - {1'b0,prior[15:8]};
    db <= {1'b0,pixel[7:0]}   - {1'b0,prior[7:0]};
    ar <= absolute(dr);
    ag <= absolute(dg);
    ab <= absolute(db);
    start0 <= line_first;
    start1 <= start0;
    magnitude <= start1 ? 10'd0 : {2'b0,ar}+{2'b0,ag}+{2'b0,ab};
    energy <= weight(magnitude[9:6]);
    slot0 <= slot;
    slot1 <= slot0;
    clear0 <= (py==0 && first_group);
    clear1 <= clear0;
    // RAM read to write takes three clocks. Each bucket is revisited
    // after at least four, even for consecutive valid pixels.
    index0 <= index;
    index1 <= index0;
    tag <= index1;
    ram_q <= sums[finished ? index1 : slot1];
    prev <= zero0 ? 22'd0 : ram_q;
    zero0 <= clear1;
    wr0 <= slot1;
    wr1 <= wr0;
    wr2 <= wr1;
    subtotal <= prev + {15'd0,energy};
    if (take[4] && req1) sums[wr2] <= subtotal;
end
always @(posedge cap_clk or negedge reset_n)
    if (!reset_n) begin req0<=0; req1<=0; ok0<=0; ok1<=0; end
    else begin req0<=request; req1<=req0; ok0<=source_ok; ok1<=ok0; end

always @(posedge cap_clk or negedge reset_n) begin
    if (!reset_n) begin
        running<=0; finished<=0; failed<=0; next_x<=0; next_y<=0;
        take<=0; last<=0;
        frozen<=0;
    end else if (!req1) begin
        running<=0; finished<=0; failed<=0;
        next_x<=0; next_y<=0;
        take<=0; last<=0;
        frozen<=0;
    end else begin
        if (!ok1 || !legal) failed<=1;
        take <= {take[4:0],sample};
        last <= {last[4:0],sample && eof};
        if (pixel_valid && running && eol) next_y <= next_y+1'b1;
        if (sample) begin
            if (px != {2'b0,next_x} || py != {2'b0,next_y}) failed<=1;
            next_x <= eol ? 9'd0 : next_x+1'b1;
            running <= !eof;
        end
        frozen<=finished;
        if (last[4]) finished<=1;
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
