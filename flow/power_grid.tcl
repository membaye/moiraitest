# After the layout: is every power shape connected, the memories included?
#
# The flow's own check of the power grid runs before the step that extends the stripes over the two
# SRAM macros (Project.ExtendPowerStripes), so it reports them as unconnected and its result is set
# aside (ERROR_ON_PDN_VIOLATIONS 0, RUN_IRDROP_REPORT false in src/config.json).  This asks the same
# question of the finished layout, where the answer counts.  It changes nothing.
read_db $::env(ODB)
foreach net {VPWR VGND} {
  if {[catch {check_power_grid -net $net -error_file power_grid_$net.txt} msg]} {
    puts "POWER GRID $net: NOT connected everywhere: $msg"
  } else {
    puts "POWER GRID $net: every shape is connected"
  }
}
