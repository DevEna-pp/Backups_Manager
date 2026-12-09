@echo off
cd /d "%~dp0"
echo Creando entorno virtual...
python -m venv venv
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python generar_env.py
echo.
echo Instalacion lista. Ahora ejecuta crear_usuario.bat y luego sembrar_datos.bat (solo la primera vez).
pause
