// How long is the way round?  One thread pulls a pin low; another waits for
// that edge.  Each tells the host its own logical time, and the difference is
// the latency setting plus four: the write reaches the pad after LAT cycles,
// the pad is sampled at the next clock edge, passes two flip-flops, and is
// filed in the history.  A program that reads back what it drives (I2C, CAN,
// 1-Wire) has to allow for exactly this.
.pin P 0
loop:   pin  P=1          #40
        spin watch
        nop               #20
        since r1, 0                 // r1 = now
        pin  P=0
        pushw r1, 0                 // channel 0: when the pin was written
        nop  end
watch:  nop  @neg P
        since r2, 0
        pushw r2, 1                 // channel 1: when the edge was seen
        nop  end
