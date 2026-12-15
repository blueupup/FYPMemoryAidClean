@echo off
rem Double click this file to open the memory aid window (no black terminal window stays open).
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py" ui
