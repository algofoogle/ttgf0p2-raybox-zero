# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = \
	rbz_options.v								\
	raybox-zero/src/rtl/fixed_point_params.v	\
	raybox-zero/src/rtl/helpers.v				\
	raybox-zero/src/rtl/doors.v					\
	raybox-zero/src/rtl/debug_overlay.v			\
	raybox-zero/src/rtl/lzc.v					\
	raybox-zero/src/rtl/map_overlay.v			\
	raybox-zero/src/rtl/map_rom.v				\
	raybox-zero/src/rtl/pov.v					\
	serial_mul/reciprocal.v						\
	raybox-zero/src/rtl/row_render.v			\
	raybox-zero/src/rtl/spi_registers.v			\
	raybox-zero/src/rtl/vga_mux.v				\
	raybox-zero/src/rtl/vga_sync.v				\
	serial_mul/wall_tracer.v					\
	raybox-zero/src/rtl/rbzero.v				\
	raybox-zero/src/rtl/top_raybox_zero_fsm.v	\
	project.v

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
COMPILE_ARGS 		+= -I$(SRC_DIR)
# Extra include dir hacked in for raybox-zero submodule:
COMPILE_ARGS 		+= -I$(SRC_DIR)/raybox-zero/src/rtl
COMPILE_ARGS		+= -DCOCOTB_RTL_SIM

else

# Gate level simulation:
COMPILE_ARGS    += -DGL_TEST
COMPILE_ARGS    += -DFUNCTIONAL
COMPILE_ARGS    += -DUSE_POWER_PINS
COMPILE_ARGS    += -DSIM
COMPILE_ARGS    += -DUNIT_DELAY=\#1
VERILOG_SOURCES += $(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog/primitives.v
VERILOG_SOURCES += $(PDK_ROOT)/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog/gf180mcu_fd_sc_mcu7t5v0.v

# Tiny Tapeout copies the original netlist here before running Make.
GL_ORIGINAL_NETLIST := $(CURDIR)/gate_level_netlist.v
ifeq ($(PATCH_GF180_RESET_X),1)
SIM_BUILD = sim_build/gl-reset-x
GL_TEST_NETLIST = $(abspath $(SIM_BUILD))/gate_level_netlist.v
else
SIM_BUILD = sim_build/gl
GL_TEST_NETLIST = $(GL_ORIGINAL_NETLIST)
endif
VERILOG_SOURCES += $(GL_TEST_NETLIST)

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the simulated SPI texture ROM:
VERILOG_SOURCES += $(PWD)/texture_rom/W25Q128JVxIM.v
# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim

clean_frames:
	rm -rf frames_out/*.ppm
	rm -rf frames_out/*.png

animate:
	./animate.sh --

wave:
	gtkwave tb.vcd tb.gtkw


# Generate a separate simulation netlist before cocotb compiles its sources.
ifeq ($(GATES),yes)
ifeq ($(PATCH_GF180_RESET_X),1)
$(GL_TEST_NETLIST): $(GL_ORIGINAL_NETLIST) ../scripts/gf180_reset_x.py
	@set -eu; \
	  mkdir -p "$(@D)"; \
	  tmp=$$(mktemp -d "$(@D)/.reset-x.XXXXXX"); \
	  trap 'rm -rf -- "$$tmp"' EXIT; \
	  python3 ../scripts/gf180_reset_x.py "$<" \
	    --patch "$$tmp/gate_level_netlist.v" --diff; \
	  mv -- "$$tmp/gate_level_netlist.v" "$@"
endif
endif
