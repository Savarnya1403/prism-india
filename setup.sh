#!/usr/bin/env bash
# One-time setup after cloning: creates the Python environment. All data is already in the repo.
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
.venv/bin/playwright install chromium
echo "Ready. ./serve.sh to view the site at http://localhost:8790, ./refresh.sh to update data."
