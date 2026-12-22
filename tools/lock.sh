#!/bin/sh
# Run from a source checkout with uv installed. Review and test the result before release.
set -eu
cd "$(dirname "$0")/.."
uv pip compile --universal --python-version 3.12 --no-header --upgrade requirements.in -o requirements.txt
uv pip compile --universal --python-version 3.12 --no-header --upgrade requirements-dev.in -o requirements-dev.txt
