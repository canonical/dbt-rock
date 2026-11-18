#!/usr/bin/env bash

run_logged() {
    local status=0
    printf '\n>>> %s\n' "$*" | tee -a output/commands.log
    "$@" 2>&1 | tee -a output/commands.log || status=$?
    printf '<<< exit status: %s\n' "$status" | tee -a output/commands.log
    return "$status"
}
