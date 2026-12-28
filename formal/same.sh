#!/bin/sh
# Is the kernel still the same machine?   sh formal/same.sh <commit> [threads]
#
# Takes src/moirai_core.v as it was in <commit> and as it is now, pairs every register and every output by
# name, and proves that from equal states and equal inputs the two are equal one clock later (Yosys:
# equiv_make, then equiv_simple).  Both start from the same reset values, so equal after one clock is equal
# for ever.  This is how a change that is only meant to help timing is checked: not by running programs.
#
# One fact about the states that can be reached is assumed: the thread in stage X is ready, neither free
# nor waiting.  kin_props.vh proves it for the kernel of <commit> (tasks kin14, kin16 of core.sby).
#
# Exit status 0 if every pair is proved.  Needs Yosys and git.
here=$(cd "$(dirname "$0")" && pwd) || exit 1
rev=${1:?usage: sh formal/same.sh <commit> [threads]}; nt=${2:-14}
w=$(mktemp -d) || exit 1
git -C "$here" show "$rev:src/moirai_core.v" > "$w/old.v" || exit 1
cp "$here/../src/moirai_core.v" "$w/new.v"
cd "$w" || exit 1                     # so that the old kernel's include finds the one line below and nothing else
echo 'always @* if (rst_n && xv) assume (st[xth] == S_READY);' > core_props.vh
cat > same.ys <<EOT
read_verilog -formal -DFORMAL old.v
chparam -set NT $nt moirai_core
hierarchy -top moirai_core
proc; flatten; opt_clean; async2sync; opt -fast
rename moirai_core gold
design -stash gold
read_verilog new.v
chparam -set NT $nt moirai_core
hierarchy -top moirai_core
proc; flatten; opt_clean; async2sync; opt -fast
rename moirai_core gate
design -stash gate
design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
equiv_make gold gate eq
hierarchy -top eq
clean -purge
select -assert-count 1 t:\$assume
equiv_simple -seq 1 -set-assumes
equiv_status
EOT
yosys -q -l same.log same.ys > /dev/null 2>&1
r=$(sed -n 's/.*Of those cells \([0-9]*\) are proven and \([0-9]*\) are unproven.*/\1 bits proved equal, \2 not/p' same.log | tail -1)
echo "kernel of $rev against the kernel here, $nt threads: ${r:-no result (see $w/same.log)}"
case "$r" in *", 0 not") cd /; rm -rf "$w"; exit 0;; esac
grep 'Unproven' same.log | sed 's/.*: //' | head -20
exit 1
