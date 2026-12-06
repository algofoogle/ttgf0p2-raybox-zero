![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Raybox-zero on Tiny Tapeout TTBOAT26 (Best Of All Time 2026) and TTGF0p2 gf180mcuD shuttles

For more information, see: https://github.com/algofoogle/ttcad25a-raybox-zero -- That is the version that was submitted to the TTCAD25a shuttle and [the experimental TTGF0p2 shuttle](https://github.com/algofoogle/ttgf0p2-raybox-zero), and this version uses the same Verilog source code (predominantly in a git submodule located at `src/raybox-zero`).

- [Read the documentation for project](docs/info.md)

![Raybox-zero social media preview](./docs/masthead.png)

> [!NOTE]
> Extra special thanks to **Ken Pettit** ([@kdp1965](https://github.com/kdp1965)) who managed to [change](#ken-pettits-solution-to-get-get-down-to-4x2-tiles) my naive combinatorial 22x22 multiplier (and dependent reciprocal approximation logic) into a [bit-serial implementation](https://github.com/kdp1965/ttgfboat-raybox-zero/commit/9b4f14131c9c942e38e708f8a4407d9e5328718f) that eased tough setup timing and also allowed the design to fit in 4x2 TT gf180mcuD tiles instead of 3x4.

The final GDS layout for TTBOAT26 looks like this and is approximately 1.44mm x 0.33mm (about 0.47mm<sup>2</sup>):

![Rendering of TTBOAT26 GDS with 4x2 layout](./ttboat26a-gds-render.png)

## Cloning this repo

Note that this repo uses my [raybox-zero](https://github.com/algofoogle/raybox-zero) as a submodule, so be sure to clone this repo with submodule recursion:

```bash
git clone --recurse-submodules \
    git@github.com:algofoogle/ttgf0p2-raybox-zero.git
    # OR: https://github.com/algofoogle/ttgf0p2-raybox-zero
```

## Local hardening

See https://tinytapeout.com/guides/local-hardening/ but note that there are differences/enhancements which means that I normally do it like this:

### Setup

```bash
cd ttgf0p2-raybox-zero # Make sure you're in this repo first, then...
git clone https://github.com/TinyTapeout/tt-support-tools tt
source ./env-ttboat26.sh # This is basically equivalent to:
# mkdir ~/ttsetup@ttboat26
# python3 -m venv ~/ttsetup@ttboat26/venv
# source ~/ttsetup@ttboat26/venv/bin/activate
# export PDK_ROOT=~/ttsetup@ttboat26/pdk
# export PDK=gf180mcuD
# export LIBRELANE_TAG=3.1.0.dev8
#NOTE: Check that your prompt includes this, or similar: (ttboat26)
pip install -r tt/requirements.txt
pip install librelane==$LIBRELANE_TAG
```

### Hardening

You can just use the usual [Tiny Tapeout local hardening](https://tinytapeout.com/guides/local-hardening/) approach if you like, but I prefer to be able to run multiple hardens and keep the results of each, and even run many in parallel. To help with that, I've got a couple of helpers that you can run like this (from the root of the repo):

```bash
src/make_tt_config.sh src/config-try-123 # Creates src/config-try-123.json that combines src/config.json with other TT defaults.
src/harden-wrapper.sh src/config-try-123.json # Creates runs/config-try-123/ and populates it with LibreLane run data during the harden.
```

If you like, I even have a script that helps set up running of 12 hardens in parallel, where you can see them as shell "windows" in a tmux session. For example, do this:

```bash
src/make_tt_config.sh src/cfg-density79
src/make_tt_config.sh src/cfg-density80
src/make_tt_config.sh src/cfg-density81
# ...
src/make_tt_config.sh src/cfg-density90

### Then edit each of those src/cfg-density*.json files as you see fit...

# Then run hardens for all 12 in parallel:
./tmuxgrid-hardens.sh --layout tiled --panes 12 --session density-sweep -- src/cfg-density*.json

# ...finally check the results in each of runs/cfg-density*/
```


### Passing timing and Ken Pettit's serial multiplier fix

#### Why was timing harder this time?

I originally had some trouble getting this to fit in 3x4 tiles and still hit the setup timing targets, while in an earlier gf180mcuD shuttle that wasn't a problem. It turns out the earlier version's "pass" wasn't exactly hitting the true timing goal because of a long-standing LibreLane bug that prevented timing derating from being applied.

[LibreLane 3.0.7 fixed a very long-standing bug](https://github.com/librelane/librelane/blob/main/Changelog.md#307) that was basically invalidating `TIME_DERATING_CONSTRAINT` in the default SDC (and hence my derivative), which was hence incorrectly easing the timing constraints a tiny bit. Hence, between the ttgf0p2 version and ttboat26a, the (real) setup timing was harder to hit. I had to do a LOT of LibreLane runs (see the scripts [`src/make_tt_config.sh`](./src/make_tt_config.sh), [`src/harden-wrapper.sh`](./src/harden-wrapper.sh), and [`tmuxgrid-hardens.sh`](./tmuxgrid-hardens.sh)) which helped with setting up parallel runs to eventually find this combination that passed:

* LibreLane 3.1.0.dev8 (bleeding edge at the time)
* `SYNTH_STRATEGY`: `AREA 0`
* `PL_TARGET_DENSITY_PCT`: `59`

ChatGPT also generated this script for me which could be used to generate summaries and a comparison report between all runs: [`runs/timing_scorecard.py`](./runs/timing_scorecard.py) -- it also reduces key data from each (1.5GB) run directory down to a single ~200kByte file, so old runs can be cleaned up but results still analysed.

#### Ken Pettit's solution to get get down to 4x2 tiles

It turns out 3x4 tiles was too big for the TTBOAT26 shuttle: There were enough tiles at the time, but not enough room for an extra 4-high shape, so it became necessary to fit into the next biggest size: 4x2 tiles. My hardening attempts with the design as-is were not going to find a solution, but **Ken Pettit** ([@kdp1965](https://github.com/kdp1965)) graciously stepped in (thanks Ken!) to help.

Ken refactored the most contentious (?) part of my design: a combinatorial 22x22 multiplier (dependend upon also by the reciprocal-approximation logic) which also had a quirky FSM *simply* for inserting wait states to allow for the huge logic chain to settle.

Ken's solution implements a serial multiplier and revised reciprocal module, which has two benefits:

* Less logic required.
* Simpler timing.

While this repo still uses my baseline [raybox-zero](https://github.com/algofoogle/raybox-zero) RTL code as a [src/ submodule](src/raybox-zero), Ken's revised code is "patched in" by including files in [`src/serial_mul/`](./src/serial_mul/) which are then included (instead of the baseline versions) in the various places that import the overall RTL `.v` files (e.g. `info.yaml`, `test/Makefile`).

There are two catches:

* Getting the multiplication result now takes more clock cycles, so it leads to slower wall tracing. However, there's always a fixed 1-VGA-scanline timing budget for wall tracing, and the slower tracing rate should still fit fine for the default maps (but I didn't have time to test it with very distant walls before taping out). NOTE: The extra time is evident when "trace debug" is turned on (by asserting the `debug` pin).
* GL sim was failing, with X states. This appears to be a false failure (i.e. won't happen in real silicon) and a side-effect of how 4-state logic simulation work, due to a condition called 'reconvergent X-pessimism'. I had ChatGPT implement a script that attempts to patch the final GL netlist for this, as a workaround, and it seems it made the sims work as expected. For more information, see: [`test/README.md`](./test/README.md#optional-gf180-reset-x-pessimism-workaround)


## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip.

To learn more and get started, visit https://tinytapeout.com.

## Resources

- [FAQ](https://tinytapeout.com/faq/)
- [Digital design lessons](https://tinytapeout.com/digital_design/)
- [Learn how semiconductors work](https://tinytapeout.com/siliwiz/)
- [Join the community](https://tinytapeout.com/discord)
- [Build your design locally](https://www.tinytapeout.com/guides/local-hardening/)
