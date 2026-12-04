#!/usr/bin/bash

if [ -z "$1" ]; then
    echo "Usage: $0 {path}/{config_file_base_name_without_extension}"
    echo "Example: $0 src/config-attempt-123"
    echo "... will use src/config-attempt-123.json and replace runs/config-attempt-123/"
    exit 1
fi

safe_rm() {
    local root target

    [[ $# -eq 2 ]] || return 1

    root=$(realpath -e -- "$1") || return 1
    target=$(realpath -e -- "$2" 2> /dev/null)
    if [ -z "$target" ]; then
        echo "No need to delete '$2'; doesn't exist"
        return 0
    fi

    # Root must be a directory, and must not be /
    [[ -d "$root" && "$root" != "/" ]] || return 1

    # Target must be strictly beneath root
    if [[ "$target" == "$root/"* ]]; then
        if [[ -e "$target" ]]; then
            rm -rf -- "$target"
        else
            echo "No need to delete '$target'; it doesn't exist"
            return 0
        fi
    else
        printf 'Refusing to delete: %s\n' "$target" >&2
        return 1
    fi
}

configbase="${1%.json}"
configfile="${configbase}.json"
# tagname="$(echo "$configbase" | tr -c '[:alnum:][:cntrl:]' '_')"
tagname=$(basename "$configbase")
rundir="runs/$tagname"

echo "*** RUN TAG: [$tagname] -- Run dir: [$rundir] -- Config file: [$configfile] ***"

if [[ ! -e "$configfile" ]]; then
    echo "Config file '$configfile' doesn't exist; Aborting"
    exit 1
fi

mkdir -p runs

if ! safe_rm runs "$rundir"; then
    echo "Aborting"
    exit 1
fi

mkdir -p "$rundir"
#librelane --run-tag anton --force-run-dir runs/anton config.json ../magic/obs.json

if which docker; then
    docker_args="--docker-no-tty --dockerized"
else
    docker_args=""
fi

echo "$(date): Hardening..."

time librelane $docker_args --run-tag "$tagname" --pdk $PDK --force-run-dir "$rundir" "$configfile"

if egrep 'design__instance__utilization|design__instance__count__stdcell' "$rundir/final/metrics.csv"; then
    cp "$rundir/final/pnl/tt_um_algofoogle_raybox_zero.pnl.v" test/gate_level_netlist.v
    date
    ls -al test/gate_level_netlist.v "$rundir/final/gds/"*.gds
    if [ -L runs/wokwi ]; then
        rm runs/wokwi
    fi
    if [ -e runs/wokwi ]; then
        echo "runs/wokwi is not a symlink! Skipping summaries"
    else
        ln -s "$tagname" runs/wokwi
        ./tt/tt_tool.py --pdk $PDK --print-stats
        ./tt/tt_tool.py --pdk $PDK --print-cell-category | egrep 'Flip flops| total cells '
        ./tt/tt_tool.py --pdk $PDK --create-png
        mv gds_render.png "gds_render-${tagname}.png"
        ls -alh "gds_render-${tagname}.png"
    fi
    # xdg-open gds_render.png
else
    echo "FAILED?"
fi
wc -l "$rundir/error.log"

echo "$(date): END"
