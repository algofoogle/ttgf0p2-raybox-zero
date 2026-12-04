![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Raybox-zero on Tiny Tapeout TTBOAT26 (Best Of All Time 2026) and TTGF0p2 gf180mcuD shuttles

For more information, see: https://github.com/algofoogle/ttcad25a-raybox-zero -- That is the version that was submitted to the TTCAD25a shuttle and [the experimental TTGF0p2 shuttle](https://github.com/algofoogle/ttgf0p2-raybox-zero), and this version uses the same Verilog source code (predominantly in a git submodule located at `src/raybox-zero`).

- [Read the documentation for project](docs/info.md)

![Raybox-zero social media preview](./docs/masthead.png)

## Local hardening

See https://tinytapeout.com/guides/local-hardening/ but note that there are differences/enhancements which means that I normally do it like this:

### Setup

```bash
cd ttgf0p2-raybox-zero # Make sure you're in this repo, first, then...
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

```bash
src/make_tt_config.sh src/config-try-123 # Creates src/config-try-123.json that combines src/config.json with other TT defaults.
src/harden-wrapper.sh src/config-try-123.json # Creates runs/config-try-123/ and populates it with LibreLane run data during the harden.
```

### Passing timing

[LibreLane 3.0.7 fixed a very long-standing bug](https://github.com/librelane/librelane/blob/main/Changelog.md#307) that was basically invalidating `TIME_DERATING_CONSTRAINT` in the default SDC (and hence my derivative), which was hence incorrectly easing the timing constraints a tiny bit. Hence, between the ttgf0p2 version and ttboat26a, the (real) setup timing was harder to hit. I had to do a LOT of LibreLane runs (see the scripts [`src/make_tt_config.sh`](./src/make_tt_config.sh), [`src/harden-wrapper.sh`](./src/harden-wrapper.sh), and [`tmuxgrid.sh`](./tmuxgrid.sh)) which helped with setting up parallel runs to eventually find this combination that passed:

* LibreLane 3.1.0.dev8 (bleeding edge at the time)
* `SYNTH_STRATEGY`: `AREA 0`
* `PL_TARGET_DENSITY_PCT`: `59`

ChatGPT also generated this script for me which could be used to generate summaries and a comparison report between all runs: [`runs/timing_scorecard.py`](./runs/timing_scorecard.py)


## What is Tiny Tapeout?

Tiny Tapeout is an educational project that aims to make it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip.

To learn more and get started, visit https://tinytapeout.com.

## Set up your Verilog project

1. Add your Verilog files to the `src` folder.
2. Edit the [info.yaml](info.yaml) and update information about your project, paying special attention to the `source_files` and `top_module` properties. If you are upgrading an existing Tiny Tapeout project, check out our [online info.yaml migration tool](https://tinytapeout.github.io/tt-yaml-upgrade-tool/).
3. Edit [docs/info.md](docs/info.md) and add a description of your project.
4. Adapt the testbench to your design. See [test/README.md](test/README.md) for more information.

The GitHub action will automatically build the ASIC files using [LibreLane](https://www.zerotoasiccourse.com/terminology/librelane/).

## Enable GitHub actions to build the results page

- [Enabling GitHub Pages](https://tinytapeout.com/faq/#my-github-action-is-failing-on-the-pages-part)

## Resources

- [FAQ](https://tinytapeout.com/faq/)
- [Digital design lessons](https://tinytapeout.com/digital_design/)
- [Learn how semiconductors work](https://tinytapeout.com/siliwiz/)
- [Join the community](https://tinytapeout.com/discord)
- [Build your design locally](https://www.tinytapeout.com/guides/local-hardening/)
