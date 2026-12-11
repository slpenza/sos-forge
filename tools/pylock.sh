#!/usr/bin/env bash
# Rewrite requirements-release.txt, every Python package the release installs, pinned with its hashes (design/v0/v0.9.36.md,
# stevenpenza.com's release standard from its v0.7.196). It reads what pyproject.toml needs to run, test and build, plus
# `build`, and resolves them for Python 3.13 on any platform. Run it after changing pyproject.toml's dependencies;
# tests/test_workflows.py fails until the file covers them. Needs uv.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# The build backend too: the release installs and builds without isolation, so nothing outside this file is fetched.
build=$(python3 -c 'import tomllib; print("\n".join(tomllib.load(open("pyproject.toml", "rb"))["build-system"]["requires"]))')
printf '%s\nbuild\n' "$build" |
  uv pip compile --quiet --universal --python-version 3.13 --generate-hashes --extra dev \
    --custom-compile-command tools/pylock.sh --output-file requirements-release.txt pyproject.toml -
echo "requirements-release.txt: $(grep -c '^[a-z]' requirements-release.txt) packages"
