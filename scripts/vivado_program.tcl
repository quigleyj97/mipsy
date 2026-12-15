# Program the first XC7A200T on the first JTAG target with a bitstream.
# Usage: vivado -mode batch -source scripts/vivado_program.tcl -tclargs <file.bit>

set bitfile [lindex $argv 0]

open_hw_manager
connect_hw_server
open_hw_target

set device [lindex [get_hw_devices xc7a200t*] 0]
if {$device eq ""} {
    error "No xc7a200t found on the JTAG chain: is the cable connected and the board powered?"
}
current_hw_device $device
set_property PROGRAM.FILE $bitfile $device
program_hw_devices $device

close_hw_target
disconnect_hw_server
close_hw_manager
