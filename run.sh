#!/usr/bin/env bash
# Launch the ATLAS Engine Streamlit dashboard.
# Usage: ./run.sh
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
    echo "[atlas] creating virtualenv .venv"
    python3 -m venv .venv
fi

# shellcheck source=/dev/null
source .venv/bin/activate

echo "[atlas] installing requirements"
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

echo "[atlas] starting Streamlit on http://localhost:8501"
exec streamlit run ui_layer/app.py
