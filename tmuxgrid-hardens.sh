#!/usr/bin/env bash
# Launch one LibreLane config per tmux pane. Run with --help for examples.
set -euo pipefail

function load_tt_env() {
    local expected_venv="(ttgf0p2)"
    local expected_venv_alt="(ttboat26)"
    local actual_venv_prompt=$(echo $VIRTUAL_ENV_PROMPT)
    if [[ "$actual_venv_prompt" == "$expected_venv" ]]; then
        echo "OK: Using $expected_venv VENV"
    elif [[ "$actual_venv_prompt" == "$expected_venv_alt" ]]; then
        echo "OK: Using $expected_venv_alt VENV"
    else
        echo "Sourcing env-ttboat26.sh"
        source ./env-ttboat26.sh
        echo "VENV loaded: $VIRTUAL_ENV_PROMPT"
    fi
}


run_variant() {
    local config=$1
    local tag=${config##*/}
    tag=${tag%.json}
    load_tt_env
    echo "Hello:"
    echo "config: $config"
    echo "tag: $tag"
    src/harden-wrapper.sh "src/$tag"
    #librelane --pdk gf180mcuD --run-tag "$tag" "$config"
}

# tmux starts a fresh Bash process in every pane.
if [[ ${1-} == --internal-pane ]]; then
    [[ $# == 2 ]] || exit 2
    if run_variant "$2"; then
        status=0
    else
        status=$?
    fi
    printf '\n%s finished (exit %d)\n' "$2" "$status"
    #exit "$status"
    exec "$BASH" -i
fi

usage() {
    cat <<'HELP'
Usage: tmuxgrid-hardens.sh [--layout LAYOUT] [--panes N] [--session NAME]
                           [--detached] [--] CONFIG.json ...

Defaults: tiled layout, one pane per config (up to 12), a new session.
If supplied, --panes must equal the number of config arguments.
Run from your project root after copying the batch configs into src/.

  ./tmuxgrid-hardens.sh --panes 12 -- src/t42-b1*.json
  ./tmuxgrid-hardens.sh --layout tiled --session harden-b2 -- src/t42-b2*.json

Use --detached to start without attaching. Ctrl+B then arrow keys moves
between panes. Ctrl+B then d detaches. :kill-session closes the session.
Finished panes retain their last output until the session is closed.
HELP
}

fail() { printf 'tmuxgrid: %s\n' "$*" >&2; exit 2; }

cat <<EOH
I'm about to create a grid of shell windows in tmux.

Before doing this, you should maximise your terminal and shrink its font
a few points else you'll probably get columns instead of a grid.

To navigate between tmux windows, use CTRL+B and then arrow keys.
Note that CTRL+B times out after a couple of seconds.

You can access other tmux commands by doing CTRL+B and then typing, say:
  :kill<TAB>
That is, the colon goes into command mode, you can start typing a command,
and press the TAB key to see auto-complete options.

NOTE: Closing the whole terminal window without properly shutting down
tmux will probably leave tmux running in the background. To exit tmux,
you can do:
  :kill-session
...and to kill off individual panes, you can do:
  :killp

To detach the whole tmux session (leaving all panes running still in
background), do CTRL+B then press d

To list tmux sessions do: tmux ls

To reattach to a tmux session, do the following, optionally with: -t <SessionName>
tmux attach

***RECOMMENDED: Copy these instructions for your reference while tmux is foregrounded***

EOH
read -r -p "Press ENTER when you're ready to continue, or otherwise CTRL+C..." || true

layout=tiled
expected=
session=harden-$$
detached=false
while (($#)); do
    case $1 in
        --layout|--panes|--session)
            (($# >= 2)) || fail "$1 needs a value"
            case $1 in
                --layout) layout=$2 ;;
                --panes) expected=$2 ;;
                --session) session=$2 ;;
            esac
            shift 2 ;;
        --detached) detached=true; shift ;;
        -h|--help) usage; exit 0 ;;
        --) shift; break ;;
        -*) fail "unknown option $1" ;;
        *) break ;;
    esac
done

(( $# >= 1 && $# <= 12 )) || fail "give 1 to 12 config files"
[[ -z $expected || $expected == "$#" ]] || fail "--panes must match the config count ($#)"
[[ $session =~ ^[a-zA-Z0-9_-]+$ ]] || fail "invalid session name"
command -v tmux >/dev/null || fail "tmux was not found"

configs=()
declare -A tags=()
for config; do
    [[ -f $config && $config == *.json ]] || fail "missing JSON config: $config"
    tag=${config##*/}
    tag=${tag%.json}
    [[ -n $tag && ! ${tags[$tag]+set} ]] || fail "empty or duplicate run tag: $tag"
    tags[$tag]=1
    # Absolute paths preserve the working directory and avoid option-like arguments.
    [[ $config == /* ]] || config=$PWD/$config
    configs+=("$config")
done
script=${BASH_SOURCE[0]}
[[ $script == /* ]] || script=$PWD/$script

size=()
if [[ -t 0 ]] && read -r height width < <(stty size); then
    if (( height > 0 && width > 0 )); then
        size=(-x "$width" -y "$height")
    fi
fi

# First build the entire layout. A split failure leaves no half-started batch.
read -r session_id first_pane < <(tmux new-session -d -P -F '#{session_id} #{pane_id}' \
    -s "$session" -c "$PWD" "${size[@]}" -- sleep 2147483647) ||
    fail "could not create session $session"
trap 'tmux kill-session -t "$session_id" 2>/dev/null || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
tmux set-option -w -t "$first_pane" remain-on-exit on
for ((i=1; i<${#configs[@]}; i++)); do
    tmux split-window -d -t "$first_pane" -c "$PWD" -- sleep 2147483647
    tmux select-layout -t "$first_pane" tiled
done
if (( ${#configs[@]} > 1 )); then
    tmux select-layout -t "$first_pane" "$layout"
fi

# Assign arguments in visual order after applying the chosen layout.
pane_rows=$(tmux list-panes -t "$first_pane" -F '#{pane_top} #{pane_left} #{pane_id}' |
    sort -k1,1n -k2,2n)
mapfile -t panes <<< "$pane_rows"
(( ${#panes[@]} == ${#configs[@]} )) || fail "unexpected pane count"
for i in "${!configs[@]}"; do
    read -r _ _ pane <<< "${panes[i]}"
    tmux respawn-pane -k -t "$pane" -c "$PWD" -- "$BASH" "$script" --internal-pane "${configs[i]}"
done

trap - EXIT INT TERM
if $detached; then
    printf 'Attach with tmux attach-session -t %s\n' "$session"
elif [[ -n ${TMUX-} ]]; then
    tmux switch-client -t "$session_id"
else
    tmux attach-session -t "$session_id"
fi
