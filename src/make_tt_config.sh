#!/usr/bin/bash

#NOTE: This should be run from the root of the repo, i.e. ./src/make_tt_config.sh config

expected_venv="(ttgf0p2)"
expected_venv_alt="(ttboat26)"
actual_venv_prompt=$(echo $VIRTUAL_ENV_PROMPT)
if [[ "$actual_venv_prompt" == "$expected_venv" ]]; then
    echo "OK: Using $expected_venv VENV"
elif [[ "$actual_venv_prompt" == "$expected_venv_alt" ]]; then
    echo "OK: Using $expected_venv_alt VENV"
else
    echo "Aborting: VIRTUAL_ENV_PROMPT is '"$actual_venv_prompt"'; expected '$expected_venv' or '$expected_venv_alt'"
    echo "You should make sure you do (say): source ./env-ttboat26.sh"
    echo "If you want to force the harden to run anyway, you can do (say):"
    echo "  VIRTUAL_ENV_PROMPT='$expected_venv' $0 $*"
    exit 1
fi

if [ -z "$1" ]; then
    echo "Usage: $0 {path}/{configfile_without_json_extension}"
    echo "Example: $0 src/myconfig"
    echo "... will create src/user_config.json then rename it to src/myconfig.json"
    exit 1
fi

if [[ 'src/config' == "$1" || 'src/config.json' == "$1" ]]; then
    echo "Aborting: Don't use the name 'config' as it would overwrite"
    echo "the Tiny-Tapeout-expected src/config.json"
    exit 1
fi

if [[ "$(basename $(pwd))" == "src" ]]; then
    echo "WARNING: It looks like you ran this from the src/ directory."
    echo "Normally you'd run it from the root of the repo, i.e.:"
    echo "  ./src/make_tt_config.sh myconfigname"
    read -r -p "Press ENTER to continue, or CTRL+C to abort..."
fi

configbase="${1%.json}"
configfile="${configbase}.json"

echo "Regenerating user config..."
./tt/tt_tool.py --pdk $PDK --create-user-config
# sed -i -re 's/^[{]/{"ROUTING_CORES":20,/' src/user_config.json
mv src/config_merged.json "$configfile"
ls -al "$configfile"
echo "Top 5 lines of '$configfile':"
head -5 "$configfile"
echo "Optionally edit this file, make varied copies of it..."
echo "...then you can try running: $(dirname "$0")/harden-wrapper.sh \"$configbase\""
echo "(with harden-wrapper.sh, each will get its own respective runs/xxx tag directory)"
