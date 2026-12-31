# After the layout: how far does the supply sag on its way to the cells?
#
# The flow's own voltage-drop report is switched off (RUN_IRDROP_REPORT false in src/config.json), because
# OpenROAD will not analyse VPWR while its check calls the stripes over the two memories shorts; docs/LAYOUT.md
# says why they are not.  This asks the question of the finished layout with the two memories taken out of the
# picture, in memory only: an instance that is not placed is not looked at, neither its blockages nor its pins
# nor the 0.2 mW it uses.  It changes nothing on disk.
#
# The current is the timing analysis's estimate of the power at the typical corner (no record of what the chip
# does: its default activity), spread over the cells that use it.  Two answers for each net:
#   as the layout has it: every Metal4 stripe is a pin of the macro along its whole length;
#   the harder case: the supply reaches each stripe only at its two ends and has to travel along it.
# Above the stripes is Tiny Tapeout's own grid, which is not in this layout.
read_db $::env(ODB)
foreach lib $::env(LIBS) { read_liberty $lib }
read_sdc $::env(SDC)
read_spef $::env(SPEF)
set_propagated_clock [all_clocks]
set block [ord::get_db_block]
foreach inst [$block getInsts] {
  if {[string match "RM_IHPSG13*" [[$inst getMaster] getName]]} { $inst setPlacementStatus UNPLACED }
}
foreach name {VPWR VGND} volt {1.2 0.0} {
  set f [open ends_$name.csv w]
  foreach bterm [[$block findNet $name] getBTerms] {
    foreach bpin [$bterm getBPins] {
      foreach box [$bpin getBoxes] {
        set x [expr {([$box xMin] + [$box xMax]) / 2000.0}]; set w [expr {([$box xMax] - [$box xMin]) / 1000.0}]
        puts $f "$x,[expr {[$box yMin] / 1000.0 + $w / 2}],$w,$volt"
        puts $f "$x,[expr {[$box yMax] / 1000.0 - $w / 2}],$w,$volt"
      }
    }
  }
  close $f
}
foreach {net volt} {VPWR 1.2 VGND 0.0} {
  set_pdnsim_net_voltage -net $net -voltage $volt
  puts "VOLTAGE DROP $net, every stripe a source along its length:"
  if {[catch {analyze_power_grid -net $net} msg]} { puts "VOLTAGE DROP $net: not computed: $msg" }
  puts "VOLTAGE DROP $net, sources only at the two ends of every stripe:"
  if {[catch {analyze_power_grid -net $net -vsrc ends_$net.csv} msg]} { puts "VOLTAGE DROP $net: not computed: $msg" }
}
