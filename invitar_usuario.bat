@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
set FLASK_APP=app.py
set /p CORREOS=Correo(s) separados por espacio: 
flask invite-user %CORREOS%
pause
