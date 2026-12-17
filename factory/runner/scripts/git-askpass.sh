#!/bin/sh
# Called by git whenever it needs credentials for HTTPS remotes.
# The runner sets GIT_ASKPASS to this script and RUNNER_GIT_TOKEN in the
# subprocess env so the token is NEVER written to a URL and NEVER stored
# in .git/config.
#
# Git invokes this script with the prompt text as $1 (e.g. "Username for
# 'https://github.com': " or "Password for '...': "). We reply based on
# the first word.
case "$1" in
    Username*) printf '%s' "x-access-token" ;;
    Password*) printf '%s' "$RUNNER_GIT_TOKEN" ;;
    *) exit 1 ;;
esac
