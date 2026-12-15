# ALINX AX7203 (XC7A200T-2FBG484I) pin constraints.
# Pins come from the AX7203 user manual. Banks 34 and 35 run at 1.5 V (DDR3);
# the carrier board I/O used here runs at 3.3 V.

set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

# Boot from the on-board quad SPI flash.
set_property CONFIG_MODE SPIx4 [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 12 [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]

## 200 MHz differential oscillator (core board, bank 34 MRCC)
set_property -dict {PACKAGE_PIN R4 IOSTANDARD DIFF_SSTL15} [get_ports sys_clk_p]
set_property -dict {PACKAGE_PIN T4 IOSTANDARD DIFF_SSTL15} [get_ports sys_clk_n]
create_clock -name sys_clk -period 5.000 [get_ports sys_clk_p]

## Reset key (core board, bank 34, active low)
set_property -dict {PACKAGE_PIN T6 IOSTANDARD LVCMOS15} [get_ports rst_n]

## User keys KEY1, KEY2 (carrier board, active low)
set_property -dict {PACKAGE_PIN J21 IOSTANDARD LVCMOS33} [get_ports {key_n[0]}]
set_property -dict {PACKAGE_PIN E13 IOSTANDARD LVCMOS33} [get_ports {key_n[1]}]

## User LEDs LED1-LED4 (carrier board, active low)
set_property -dict {PACKAGE_PIN B13 IOSTANDARD LVCMOS33} [get_ports {led_n[0]}]
set_property -dict {PACKAGE_PIN C13 IOSTANDARD LVCMOS33} [get_ports {led_n[1]}]
set_property -dict {PACKAGE_PIN D14 IOSTANDARD LVCMOS33} [get_ports {led_n[2]}]
set_property -dict {PACKAGE_PIN D15 IOSTANDARD LVCMOS33} [get_ports {led_n[3]}]

## User LED (core board, bank 34, active low)
set_property -dict {PACKAGE_PIN W5 IOSTANDARD LVCMOS15} [get_ports core_led_n]

## USB-UART (CP2102). Directions are from the FPGA's side.
set_property -dict {PACKAGE_PIN N15 IOSTANDARD LVCMOS33} [get_ports uart_tx]
set_property -dict {PACKAGE_PIN P20 IOSTANDARD LVCMOS33} [get_ports uart_rx]

## Keys and UART RX are asynchronous to the core clock, and LEDs and UART TX
## have no external timing requirement.
set_false_path -from [get_ports {rst_n key_n[*] uart_rx}]
set_false_path -to [get_ports {led_n[*] core_led_n uart_tx}]
