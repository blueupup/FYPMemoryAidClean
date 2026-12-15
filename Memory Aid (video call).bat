@echo off
rem Double click this file to open the memory aid straight in video call mode (a small panel on top of the call).
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py" ui --screen
