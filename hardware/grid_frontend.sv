// One raster-ordered BGR pair per valid clock. No detector handshake.
// rst is synchronous. The first valid pixel after reset is the top left.
// Stage sparse tile addresses over a separate control port. Commit for one frame.
module grid_frontend #(
    parameter integer WIDTH = 576,
    parameter integer HEIGHT = 324,
    parameter integer TILE = 24,  // >= 4
    parameter integer THRESHOLD = 38,
    localparam integer COLS = (WIDTH + TILE - 1) / TILE,
    localparam integer ROWS = (HEIGHT + TILE - 1) / TILE,
    localparam integer TILES = COLS * ROWS,
    localparam integer AW = TILES > 1 ? $clog2(TILES) : 1,
    localparam integer CW = COLS > 1 ? $clog2(COLS) : 1,
    localparam integer RW = ROWS > 1 ? $clog2(ROWS) : 1
) (
    input  wire clk, rst, valid,
    input  wire [23:0] camera_bgr, expected_bgr,
    input  wire irq_ack,
    input  wire watch_set, watch_commit,
    input  wire [AW-1:0] watch_address,
    output wire watch_ready,
    output reg tile_valid, frame_done,
    output reg [CW-1:0] tile_col,
    output reg [RW-1:0] tile_row,
    output reg [2:0] flags,  // modified, urgent, active
    output reg wake, irq, irq_watched,
    output reg [CW-1:0] irq_col,
    output reg [RW-1:0] irq_row
);
    localparam integer TW = $clog2(TILE);
    localparam integer LAST_W = WIDTH - (COLS-1)*TILE;
    localparam integer LAST_H = HEIGHT - (ROWS-1)*TILE;
    localparam integer SMALL = LAST_W * LAST_H < 4 ? LAST_W * LAST_H : 4;
    reg [TW-1:0] dx, dy;
    reg [CW-1:0] col;
    reg [RW-1:0] row;
    // Atomically consume a committed map on the first beat. Partial or
    // missing writes expire. The raster never waits for the control port.
    reg [TILES-1:0] staged, current;
    reg pending;
    wire start = valid && dx == 0 && dy == 0 && col == 0 && row == 0;
    wire [AW-1:0] address = AW'(row * COLS + 32'(col));
    wire watch = start ? (pending && staged[0]) : current[address];
    assign watch_ready = !rst && !pending && !start;
    always @(posedge clk) begin
        if (rst || start) begin
            current <= (!rst && pending) ? staged : '0;
            staged <= '0;
            pending <= 0;
        end else if (watch_ready) begin
            if (watch_set && 32'(watch_address) < TILES)
                staged[watch_address] <= 1;
            if (watch_commit)
                pending <= 1;
        end
    end

    // Only one tile row of state. Ignore the old contents at each tile origin.
    reg [6:0] counts [0:COLS-1];
    wire [6:0] prior = (dx == 0 && dy == 0) ? 7'd0 : counts[col];
    wire last_col = col == CW'(COLS-1);
    wire last_row = row == RW'(ROWS-1);
    wire end_x = dx == (last_col ? TW'(LAST_W-1) : TW'(TILE-1));
    wire end_y = dy == (last_row ? TW'(LAST_H-1) : TW'(TILE-1));

    function automatic [7:0] delta(input [7:0] a, input [7:0] b);
        delta = a > b ? a-b : b-a;
    endfunction
    wire [7:0] b = delta(camera_bgr[7:0], expected_bgr[7:0]);
    wire [7:0] g = delta(camera_bgr[15:8], expected_bgr[15:8]);
    wire [7:0] r = delta(camera_bgr[23:16], expected_bgr[23:16]);
    wire [7:0] bg = b > g ? b : g;
    wire [7:0] peak = bg > r ? bg : r;
    wire high = peak[7];
    wire [2:0] changed = (peak >= 8'(THRESHOLD) && prior[2:0] < 4) ? prior[2:0]+1'b1 : prior[2:0];
    wire [2:0] hot = (high && prior[5:3] < 4) ? prior[5:3]+1'b1 : prior[5:3];
    wire modified = prior[6] || (peak != 0);
    wire active = hot != 0 || changed >= ((last_col && last_row) ? 3'(SMALL) : 3'd4);
    // Speculative interrupt adds an earlier path. The ordinary fourth hit
    // remains independent of all software decisions, even on a watched tile.
    wire event_now = high && ((watch && prior[5:3] == 0) || prior[5:3] == 3);

    always @(posedge clk) begin
        tile_valid <= 0;
        frame_done <= 0;
        wake <= 0;
        if (rst) begin
            col <= 0;
            row <= 0;
            dx <= 0;
            dy <= 0;
            irq <= 0;
            irq_watched <= 0;
            irq_col <= 0;
            irq_row <= 0;
            tile_col <= 0;
            tile_row <= 0;
            flags <= 0;
        end else begin
            if (irq_ack)
                irq <= 0;
            if (valid) begin
                counts[col] <= {modified, hot, changed};
                wake <= event_now;
                if (event_now && (!irq || irq_ack)) begin
                    irq <= 1;
                    irq_col <= col;
                    irq_row <= row;
                    irq_watched <= prior[5:3] == 0;
                end
                if (end_x && end_y) begin
                    tile_valid <= 1;
                    tile_col <= col;
                    tile_row <= row;
                    flags <= {modified, hot == 4, active};
                    frame_done <= last_col && last_row;
                end
                if (end_x) begin
                    dx <= 0;
                    col <= last_col ? 0 : col + 1'b1;
                    if (last_col) begin
                        dy <= end_y ? 0 : dy + 1'b1;
                        if (end_y)
                            row <= last_row ? 0 : row + 1'b1;
                    end
                end else begin
                    dx <= dx + 1'b1;
                end
            end
        end
    end
endmodule
