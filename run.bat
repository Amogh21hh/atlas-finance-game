@echo off
REM Launch the ATLAS Engine Streamlit dashboard on Windows.
REM Usage: double-click run.bat OR run from cmd / PowerShell.

cd /d "%~dp0"

if not exist .venv (
    echo [atlas] creating virtualenv .venv
    python -m venv .venv
)

call .venv\Scripts\activate.bat

echo [atlas] installing requirements
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

echo [atlas] starting Streamlit on http://localhost:8501
streamlit run ui_layer\app.py
