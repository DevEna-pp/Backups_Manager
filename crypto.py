import os
from cryptography.fernet import Fernet, InvalidToken

_f = Fernet(os.environ["FERNET_KEY"].encode())

CLAVE_DISTINTA = ("No se pudo descifrar una contraseña guardada: la FERNET_KEY del archivo .env "
                  "no es la que se usó al guardarla. Restaura el .env original o ejecuta "
                  "restablecer_contrasenas.bat para escribirlas de nuevo.")


def enc(text):
    return _f.encrypt(text.encode()).decode() if text else None


def dec(token):
    if not token:
        return None
    try:
        return _f.decrypt(token.encode()).decode()
    except InvalidToken:
        raise RuntimeError(CLAVE_DISTINTA) from None
