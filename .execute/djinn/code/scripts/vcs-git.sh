#!/bin/sh
# Copyright (C) MMVIII - MMXXVI Execute Software.  All rights reserved.
# Git transport for bootstrap and the isolated VCS provider. Keep the active
# index and pass every argument literally. Never run an interactive prompt.
set -eu
export GIT_TERMINAL_PROMPT=0 GIT_PAGER=cat
exec git --no-replace-objects "$@"
