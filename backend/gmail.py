"""Local OAuth for a desktop client. Only GET requests are made to the Gmail API."""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from backend.settings import settings

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR = "https://www.googleapis.com/auth/calendar.events.readonly"
TOKEN = "https://oauth2.googleapis.com/token"
MESSAGES = "https://gmail.googleapis.com/gmail/v1/users/me/messages"


def files():
    root = settings.database_path.parent
    return root / "gmail-client.json", root / "gmail-token.json"


ACCOUNT = re.compile(r"[a-z][a-z0-9_-]{0,30}")


def account_files(account):
    if not ACCOUNT.fullmatch(account):
        raise SetupError("Nombre inválido. Usa letras minúsculas, números, guion o guion bajo.")
    config, primary = files()
    if account == "primary":
        return config, primary
    return config, primary.parent / "gmail-accounts" / ("token-" + account + ".json")


def accounts():
    root = files()[1].parent / "gmail-accounts"
    return ["primary"] + sorted(
        p.stem[6:]
        for p in root.glob("token-*.json")
        if p.is_file() and not p.is_symlink() and ACCOUNT.fullmatch(p.stem[6:]) and p.stem[6:] != "primary"
    )


def address(client, bearer):
    return (
        client.get(MESSAGES.rsplit("/", 1)[0] + "/profile", headers={"Authorization": "Bearer " + bearer})
        .raise_for_status()
        .json()["emailAddress"]
        .lower()
    )


def calendar_files():
    root = settings.database_path.parent
    return root / "calendar-client.json", root / "calendar-token.json"


class SetupError(ValueError):
    pass


def credentials(path=None):
    path = path or files()[0]
    if not path.is_file():
        extra = path.with_suffix(".json.json")
        if extra.is_file():
            raise SetupError(f"Doble extensión. Renombra {extra} a {path.name}.")
        raise SetupError(f"Falta el archivo de cliente OAuth de escritorio en {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise SetupError(f"El archivo {path} no contiene JSON válido.") from None
    client = data.get("installed") if isinstance(data, dict) else None
    if not isinstance(client, dict):
        raise SetupError("Descarga credenciales OAuth de tipo aplicación de escritorio.")
    for key in ("client_id", "client_secret"):
        if not isinstance(client.get(key), str) or not client[key].strip():
            raise SetupError(f"Falta {key} en {path.name}. Descarga el archivo completo.")
    return {k: client[k] for k in ("client_id", "client_secret")}


def check_scope(data, scope=SCOPE):
    if set(data.get("scope", scope).split()) != {scope}:
        raise SetupError("Usa un cliente dedicado con permiso exclusivo de lectura.")


def _dpapi_call(raw: bytes, *, protect: bool) -> bytes:
    import ctypes
    import sys
    from ctypes import wintypes

    if sys.platform != "win32":
        raise OSError("Windows DPAPI solo está disponible en Windows.")

    class DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    if not raw:
        return b""
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DataBlob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    flags = 0x01  # CRYPTPROTECT_UI_FORBIDDEN (current-user scope)
    if protect:
        fn = crypt32.CryptProtectData
        fn.argtypes = [
            ctypes.POINTER(DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DataBlob),
        ]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(in_blob), "Search Chamba OAuth", None, None, None, flags, ctypes.byref(out_blob))
    else:
        fn = crypt32.CryptUnprotectData
        fn.argtypes = [
            ctypes.POINTER(DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DataBlob),
        ]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(in_blob), None, None, None, None, flags, ctypes.byref(out_blob))
    if not ok:
        raise OSError(ctypes.get_last_error() or "DPAPI call failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _read_token(path):
    raw = json.loads(path.read_text(encoding="utf8"))
    if isinstance(raw, dict) and "dpapi" in raw:
        if os.name != "nt":
            raise SetupError(
                "Este token está cifrado con Windows DPAPI y no puede leerse en Linux/Docker. Vuelve a autorizar sin CHAMBA_DPAPI_TOKENS."
            )
        try:
            blob = base64.b64decode(raw["dpapi"], validate=True)
            decoded = json.loads(_dpapi_call(blob, protect=False).decode("utf8"))
        except (OSError, ValueError, TypeError) as exc:
            raise SetupError("No se pudo descifrar el token local con Windows DPAPI. Vuelve a autorizar.") from exc
        if not isinstance(decoded, dict):
            raise SetupError("El token descifrado no tiene un formato válido.")
        return decoded
    return raw


def _write_token(path, saved, *, encrypt=None):
    use_dpapi = getattr(settings, "chamba_dpapi_tokens", False) if encrypt is None else bool(encrypt)
    if use_dpapi and os.name != "nt":
        raise SetupError("CHAMBA_DPAPI_TOKENS solo está disponible en Windows nativo.")
    payload = (
        {"dpapi": base64.b64encode(_dpapi_call(json.dumps(saved).encode("utf8"), protect=True)).decode("ascii")} if use_dpapi else saved
    )
    token = json.dumps(payload)
    temp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    try:
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(token)
        temp.replace(path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def authorize(calendar=False, account="primary"):
    if calendar and account != "primary":
        raise SetupError("Calendar usa su propia autorización.")
    config, path = calendar_files() if calendar else account_files(account)
    scope = CALENDAR if calendar else SCOPE
    client = credentials(config)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    codes = []

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path != "/" or query.get("state") != [state]:
                self.send_error(400)
                return
            codes.append(query.get("code", [None])[0])
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Vuelve a la terminal para comprobar el resultado.".encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            dict(
                client_id=client["client_id"],
                redirect_uri=redirect,
                response_type="code",
                scope=scope,
                state=state,
                access_type="offline",
                prompt="select_account consent",
                code_challenge=challenge,
                code_challenge_method="S256",
            )
        )
        if not webbrowser.open(url):
            print(url)
        deadline = time.monotonic() + 180
        server.timeout = 1
        while not codes and time.monotonic() < deadline:
            server.handle_request()
    if not codes or not codes[0]:
        raise SetupError("Autorización cancelada o vencida. Reintenta y acepta en menos de 3 minutos.")
    response = httpx.post(
        TOKEN, data=dict(client, grant_type="authorization_code", code=codes[0], code_verifier=verifier, redirect_uri=redirect), timeout=20
    )
    data = response.raise_for_status().json()
    check_scope(data, scope)
    if not calendar and account != "primary":
        with httpx.Client(timeout=15) as session:
            email = address(session, data["access_token"])
        if path.exists() and _read_token(path).get("email") != email:
            raise SetupError("Esta etiqueta pertenece a otra cuenta. Usa otra etiqueta.")
        path.parent.mkdir(mode=0o700, exist_ok=True)
    saved = dict(client_id=client["client_id"], refresh_token=data["refresh_token"])
    if not calendar and account != "primary":
        saved["email"] = email
    _write_token(path, saved)
    print(("Calendar" if calendar else "Gmail") + " conectado en modo de solo lectura.")


def access(client, calendar=False, account="primary"):
    path, saved = calendar_files() if calendar else account_files(account)
    config = credentials(path)
    token = _read_token(saved)
    if token["client_id"] != config["client_id"]:
        raise ValueError("Cliente distinto")
    result = (
        client.post(TOKEN, data=dict(config, grant_type="refresh_token", refresh_token=token["refresh_token"])).raise_for_status().json()
    )
    check_scope(result, CALENDAR if calendar else SCOPE)
    return result["access_token"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Comprueba el archivo local sin abrir Google.")
    parser.add_argument("--calendar", action="store_true", help="Conecta Calendar con credenciales independientes.")
    parser.add_argument("--account", default="primary", help="Etiqueta local de Gmail o Workspace, por ejemplo trabajo.")
    args = parser.parse_args()
    try:
        if args.check:
            credentials(calendar_files()[0] if args.calendar else files()[0])
            print("Cliente OAuth de escritorio detectado. Formato correcto.")
        else:
            authorize(args.calendar, args.account)
    except SetupError as exc:
        raise SystemExit(str(exc)) from None
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"Google rechazó el intercambio OAuth (HTTP {exc.response.status_code}). Revisa el cliente.") from None
    except httpx.HTTPError:
        raise SystemExit("No se pudo contactar con Google. Comprueba tu conexión.") from None
    except OSError as exc:
        raise SystemExit(f"Error local ({exc.strerror}). Revisa los permisos de {files()[0].parent}.") from None
    except (KeyError, ValueError):
        raise SystemExit("Google no devolvió una autorización válida. Repite el consentimiento.") from None
