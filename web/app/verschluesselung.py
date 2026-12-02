"""Verschlüsselung der gespeicherten Anmeldungen (Plan 4.3, Tokens verschlüsselt in der DB).

Zoho- und später DRACOON-Tokens liegen nur verschlüsselt in der Datenbank. Der
Schlüssel steht in Infisical (``DOCUTAGO_TOKEN_SCHLUESSEL``), nie in der Datenbank
und nie im Code. Eine Datenbank-Sicherung enthält damit keine lesbaren Tokens.

* Verfahren: Fernet (AES-128-CBC + HMAC-SHA256) aus ``cryptography``.
* Schlüsselwechsel: mehrere Schlüssel mit Komma getrennt – mit dem ersten wird
  verschlüsselt, mit allen kann entschlüsselt werden. Alter Schlüssel bleibt
  hinten stehen, bis alle Tokens einmal neu geschrieben wurden.
* Jeder verschlüsselte Wert ist an Person und Dienst gebunden: Ein Wert aus einer
  anderen Zeile der Tabelle lässt sich nicht unterschieben.

Neuen Schlüssel erzeugen:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

# Nur für die lokale Entwicklung (env=dev); staging/prod starten ohne eigenen Schlüssel nicht.
DEV_SCHLUESSEL = "ZG9jdXRhZ28tbnVyLWxva2FsLW5pY2h0LXZlcndlbmQ="


class SchluesselFehler(RuntimeError):
    """Schlüssel fehlt oder ist kein gültiger Fernet-Schlüssel."""


class EntschluesselnFehlgeschlagen(RuntimeError):
    """Wert passt nicht zum Schlüssel oder gehört zu einer anderen Person/einem anderen Dienst."""


def _fernet(schluessel: str) -> Fernet:
    try:
        return Fernet(schluessel.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise SchluesselFehler(
            "DOCUTAGO_TOKEN_SCHLUESSEL ist kein gültiger Schlüssel (32 Byte, URL-sicheres Base64)."
        ) from exc


class TokenKrypto:
    def __init__(self, schluessel: str):
        teile = [s for s in (schluessel or "").split(",") if s.strip()]
        if not teile:
            raise SchluesselFehler("DOCUTAGO_TOKEN_SCHLUESSEL fehlt.")
        self._fernet = MultiFernet([_fernet(s) for s in teile])

    @staticmethod
    def _bindung(email: str, dienst: str) -> str:
        return f"{email.strip().lower()}|{dienst}|"

    def verschluesseln(self, wert: str, *, email: str, dienst: str) -> bytes:
        return self._fernet.encrypt((self._bindung(email, dienst) + wert).encode("utf-8"))

    def entschluesseln(self, daten: bytes, *, email: str, dienst: str) -> str:
        try:
            klar = self._fernet.decrypt(bytes(daten)).decode("utf-8")
        except InvalidToken as exc:
            raise EntschluesselnFehlgeschlagen("Gespeicherte Anmeldung lässt sich nicht entschlüsseln.") from exc
        bindung = self._bindung(email, dienst)
        if not klar.startswith(bindung):
            raise EntschluesselnFehlgeschlagen("Gespeicherte Anmeldung gehört zu einer anderen Person oder einem anderen Dienst.")
        return klar[len(bindung):]
