// SPDX-License-Identifier: Apache-2.0
// For formal/lec.py only: it reads the RTL with FORMAL defined and this directory first in the include path,
// so that this file, and not the kernel's properties, is what moirai_core.v includes.
//
// One wire, for one fact the proof of the netlist needs: every register that holds a thread number holds one
// below NT.  The RTL does not say what happens otherwise (it would read the fifteenth of fourteen threads,
// which Verilog calls x), and synthesis is free to do anything there.  lec.py first proves, of the RTL alone
// and by induction from reset, that this wire is always 1; only then do its other proofs take it as given.
(* keep *) reg lec_ids;      // kept though nothing in the RTL reads it
integer lec_k;
always @* begin
  lec_ids = (xth < NT) && (dth < NT);
  for (lec_k = 0; lec_k < NT; lec_k = lec_k + 1) if (par[lec_k] >= NT) lec_ids = 1'b0;
end
