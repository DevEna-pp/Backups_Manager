"""Crea el archivo .env con claves nuevas (solo si no existe)."""
import os
import secrets
from cryptography.fernet import Fernet

if os.path.exists(".env"):
    print(".env ya existe, no se toca.")
else:
    with open(".env", "w", encoding="utf-8") as f:
        f.write(f"SECRET_KEY={secrets.token_hex(32)}\n")
        f.write(f"FERNET_KEY={Fernet.generate_key().decode()}\n")
    print(".env creado con claves nuevas.")
