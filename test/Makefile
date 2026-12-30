# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = project.v moirai_sys.v moirai_core.v moirai_tape.v moirai_ram.v moirai_host.v moirai_fifo.v

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
# Cell models for the PDK in $(PDK) (ihp-sg13cmos5l or ihp-sg13g2), e.g. sg13cmos5l_stdcell.v
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
# Newer PDK versions ship the UDP (user-defined primitive) models in a separate file
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

# With SDF=<file> the netlist runs with the layout's delays instead of at zero delay.  The file is one the layout
# flow wrote (runs/wokwi/final/sdf/<corner>/); sdf_fold.py moves the wires' delays into the cells first, which
# is what Icarus Verilog can carry.  SDF_MTM says which of each delay's three figures to take, and which branch
# of a wire: max for a slow corner, min for a fast one.
ifneq ($(SDF),)
SDF_MTM      ?= max
SIM_BUILD     = sim_build/sdf_$(SDF_MTM)
SDF_FOLDED   := $(PWD)/sim_build/folded_$(SDF_MTM).sdf
SRAM_TCQ_PS  := $(shell mkdir -p $(PWD)/sim_build && python3 $(PWD)/sdf_fold.py $(SDF) $(SDF_MTM) $(SDF_FOLDED))
COMPILE_ARGS += -gspecify -T$(SDF_MTM) -DSDF_FILE=\"$(SDF_FOLDED)\" -DSRAM_TCQ_PS=$(SRAM_TCQ_PS)
endif

endif

# IHP's behavioural model of the two memories, for RTL and gate level.  With SDF, the same core in a wrapper
# that has the macro's output delay (sram_sdf.v).
ifneq ($(SDF),)
VERILOG_SOURCES += $(PWD)/sram_sdf.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
else
VERILOG_SOURCES += $(PWD)/sram_model/RM_IHPSG13_1P_512x32_c2_bm_bist.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
endif
COMPILE_ARGS    += -DFUNCTIONAL -DSIM

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim
