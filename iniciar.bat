@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
echo App en http://localhost:8000  (Ctrl+C para detener)
python app.py
pause
