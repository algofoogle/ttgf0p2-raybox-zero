# `test/`: Files supporting basic cocotb automated tests

This testbench uses [cocotb](https://docs.cocotb.org/en/stable/) to drive the DUT and check the outputs of raybox-zero wrapped within this Tiny Tapeout submission template. It was copied from: https://github.com/algofoogle/ttihp0p2-raybox-zero/tree/main/test

This builds on:
* https://github.com/algofoogle/tt05-vga-spi-rom/tree/main/src/test
* https://github.com/algofoogle/tt04-raybox-zero/tree/1.0-test/src/test
* https://github.com/TinyTapeout/tt07-verilog-template/tree/main/test

For other background on this, see [0197], [0198], and [0204].

**To actually run the tests,** go into this `test/` directory (i.e. where the `Makefile` is) and run `make -B`.


## Optional GF180 reset X-pessimism workaround

> [!NOTE]
> **tl;dr:** If you're having trouble with GL sims showing lots of "green" pixels in simulations (i.e. representing X states in the logic), it could be simply a simulation issue called "reconvergent X-pessimism" which I've seen a fair bit with this project on gf180mcuD. To try working around that, run your GL sim like this:
> 
> ```bash
> make -B GATES=yes PATCH_GF180_RESET_X=1
> ```
>
> ...which the `gl_test` step now includes by defalut in `.github/gds.yaml`.

Not always, but often I've found with these gf180mcuD hardens that the resulting GL netlist is optimised in such a way that leads to "reconvergent X-pessimism" problems. This is a simulation problem: it manifests here as reset logic not behaving as expected due to limitations (or rather side-effects) of how Icarus Verilog 4-state simulation works, exposed as X states that emerge after reset and propagate throughout, rapidly leading to lots of 'green' pixels in the simulation output frames (where green in this case indicates X outputs) and eventually full frames of green.

The short version is that the boolean logic in hardware is known to always resolve to the expected state, but the simulator can't tell that this is the case. Example: Given `Q` is an `X` state, then 4-state logic rules say that `(Q | ~Q)` is `X` but in real gates we can recognise that the expression will always be `1`. Why would this appear in a real circuit? It's a standard cell optimisation result where a reset might be implemented as DFF Q fed back to D through a particular mux/logic path that happens to fit best with certain available standard cells.

For raybox-zero hardens, it often seems that the reset logic for the VGA `vpos[0]` counter bit suffers from this problem in simulation, for whatever reason.

Anyway, ChatGPT came up with a script ([`gf180_reset_x.py`](../scripts/gf180_reset_x.py)) to try and detect these cases in any given `gate_level_netlist.v`, then (if evidence of the issue was found) create a patched version of it that *just* works around this specific issue.

From `test/`, with the powered netlist copied to `gate_level_netlist.v` (normally done already by a prior step from `runs/wokwi/final/pnl/tt_um_*.v` or whatever) and the usual simulator and PDK setup in place:

```bash
make -B GATES=yes PATCH_GF180_RESET_X=1
```

For GitHub Actions, add this to the existing Tiny Tapeout **GL test** step:

```yaml
env:
  PATCH_GF180_RESET_X: '1'
  FRAMES: 3 # Optional; without it the test has 18 frames.
```

Tiny Tapeout copies the original netlist before invoking Make. With the
flag set, Make runs the Python 3.10+ analyser and compiles the generated
`sim_build/gl-reset-x/gate_level_netlist.v`. The original remains intact.
The build log shows the findings and any unified diff. With no proven
patch, the generated copy is identical. Omit the flag to use the original
netlist directly. Use the generated copy only for functional simulation.

## More information

> [!NOTE]
> For local tests, especially where `ciel` is used for PDK management,
> you might need to find out whichever is your standard PDK version
> and do something like this to ensure you have a
> `$PDK_ROOT/$PDK/...` symlink to the actual path of your active PDK version:
>
> ```bash
> cd $PDK_ROOT
> ln -s ciel/gf180mcu/versions/YOUR_PDK_HASH_GOES_HERE/gf180mcuD gf180mcuD
> ```
>
> ...and for example, you could do this but beware how it chooses which one
> it lists first (which might not be the default one you're using):
>
> ```bash
> cd $PDK_ROOT
> ln -s "$(ls -d1 ciel/gf180mcu/versions/* | head -1)"/gf180mcuD gf180mcuD
> ```

[0204] now probably has my most comprehensive notes on how to set up your environment for local hardening (on sky130 Tiny Tapeout, at least) and testing. Note that it includes lots of stuff from my original TT04 re-testing, but further down on the page are the additional details that work for this repo and TT07.

If you run `make clean && make -B` it will run the RTL test. These render frames on my machine at about 26 seconds each.

If you run `make clean && make -B GATES=yes` it will run the GL (gate-level) test. These take about 70 seconds per frame.

Frame output files are `test/frames_out/rbz_basic_frame-???.ppm`.

> [!NOTE]
> If you change the RTL and want to do GL, remember that you'll need to reharden and then copy `../runs/wokwi/final/pnl/tt_um_algofoogle_raybox_zero.pnl.v` to `./gate_level_netlist.v`.

To view the VCD file, run: `make wave`


[0197]: https://github.com/algofoogle/journal/blob/master/0197-2024-04-02.md
[0198]: https://github.com/algofoogle/journal/blob/master/0198-2024-04-03.md
[0204]: https://github.com/algofoogle/journal/blob/master/0204-2024-05-25.md


Using Surfer

```sh
surfer tb.fst
```
