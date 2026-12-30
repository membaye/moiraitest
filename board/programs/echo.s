// Bring-up, no pins: every byte the host sends on channel 0 comes back one higher.
// Needs the program memory, a thread, a FIFO and the trace memory to work, and nothing else.
echo:   pop  r0, 0
        add  r0, 1
        push r0, 0
        jmp  echo        #2
