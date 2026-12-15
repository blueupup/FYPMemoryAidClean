@echo off
rem Runs app.py with the recognition environment in this folder (.venv).
"%~dp0.venv\Scripts\python.exe" "%~dp0app.py" %*
