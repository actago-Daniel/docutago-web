"""Einstellungen der Web-App, gelesen aus Umgebungsvariablen (Präfix DOCUTAGO_).

Alle Werte kommen aus Infisical (Projekt „docutago-web“, Umgebungen dev,
staging, prod) – es gibt keine .env-Datei mehr:
  * Server: Die Container starten über deploy/mit-infisical.sh, das die Werte
    als Umgebungsvariablen in den Prozess gibt (nur im Speicher).
  * Lokal:  werkzeuge/start_lokal.py (PyCharm „Docutago Web“) holt die
    dev-Werte mit deinem Infisical-Login.
Welche Werte es gibt: deploy/infisical-schluessel.txt

Ohne Werte (lokal, nicht angemeldet) startet die App mit Entwicklungs-
Standardwerten und der Test-Anmeldung.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "nur-lokal-nicht-verwenden"
DEV_DB_PASSWORT = "docutago-dev"
# Muss zu web/app/verschluesselung.py DEV_SCHLUESSEL passen (gültiger Fernet-Schlüssel, nur lokal)
DEV_TOKEN_SCHLUESSEL = "ZG9jdXRhZ28tbnVyLWxva2FsLW5pY2h0LXZlcndlbmQ="

# Zoho-Berechtigungen der Web-App (Phase 3/4: alles, was Qualitago lesend braucht).
# Ändert sich die Liste, stimmt jede Person beim nächsten Login einmal neu zu.
ZOHO_SCOPES = ",".join([
    "AaaServer.profile.Read",
    "ZohoCRM.users.READ",
    "ZohoCRM.modules.READ",
    "ZohoCRM.coql.READ",
    "ZohoCRM.settings.READ",
    "ZohoProjects.portals.READ",
    "ZohoProjects.projects.READ",
    "ZohoProjects.tasklists.READ",
    "ZohoProjects.tasks.READ",
])


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOCUTAGO_", extra="ignore", populate_by_name=True)

    env: str = "dev"  # dev | staging | production
    session_secret: str = DEV_SECRET
    session_max_age_s: int = 8 * 3600
    allowed_domain: str = "actago.de"

    # Datenbank: Host kommt aus Compose (db bzw. db-test), das Kennwort aus
    # Infisical (POSTGRES_PASSWORD – derselbe Wert, mit dem der db-Container startet).
    # DOCUTAGO_DATABASE_URL überschreibt alles (nur für Sonderfälle).
    database_url: str = ""
    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_name: str = "docutago"
    db_user: str = "docutago"
    db_passwort: SecretStr = Field(
        default=SecretStr(DEV_DB_PASSWORT),
        validation_alias=AliasChoices("POSTGRES_PASSWORD", "DOCUTAGO_DB_PASSWORT"),
    )
    redis_url: str = "redis://127.0.0.1:6379/0"

    # Zoho-OAuth (Client-Typ "Server-based Applications" in der API Console, Rechenzentrum EU)
    zoho_client_id: str = ""
    zoho_client_secret: SecretStr = SecretStr("")
    zoho_redirect_uri: str = "http://127.0.0.1:8000/auth/zoho/callback"
    zoho_accounts_url: str = "https://accounts.zoho.eu"
    zoho_scopes: str = ZOHO_SCOPES
    zoho_state_max_age_s: int = 600  # so lange darf die Anmeldung bei Zoho dauern
    http_timeout_s: int = 15

    # Rechte aus dem Admin-Panel (web/app/rechte.py). Der Schlüssel kommt aus Infisical
    # (AP_ACCESS_KEY, je Umgebung ein eigener), die Projekt-ID ist kein Geheimnis.
    admin_panel_api_url: str = "https://intern-admin-panel.actago.de/api"
    admin_panel_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("AP_ACCESS_KEY", "DOCUTAGO_ADMIN_PANEL_API_KEY"),
    )
    admin_panel_project_id: str = "7bd1e225-75d0-46dd-a07d-f92cbf152d9c"
    admin_panel_cache_s: int = 10  # länger verzögert jeden Entzug (Anleitung)
    admin_panel_timeout_s: int = 5

    # Schlüssel für die gespeicherten Anmeldungen (web/app/verschluesselung.py), aus Infisical.
    # Mehrere mit Komma: mit dem ersten wird verschlüsselt, alle können entschlüsseln (Wechsel).
    token_schluessel: SecretStr = SecretStr(DEV_TOKEN_SCHLUESSEL)

    # Qualitago-Tagesstand jeden Tag automatisch laden (web/app/zeitplan.py, läuft im Worker).
    # Wert: E-Mail der Person, deren gespeicherte Zoho-Anmeldung dafür genutzt wird; leer = aus.
    qualitago_autolauf: str = ""
    qualitago_autolauf_zeit: str = "07:00"  # Uhrzeit (Europe/Berlin), HH:MM

    @property
    def datenbank_url(self) -> str:
        if self.database_url:
            return self.database_url
        passwort = quote(self.db_passwort.get_secret_value(), safe="")
        return f"postgresql://{quote(self.db_user, safe='')}:{passwort}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def admin_panel_aktiv(self) -> bool:
        return bool(self.admin_panel_api_key.get_secret_value())

    @property
    def zoho_login_enabled(self) -> bool:
        return bool(self.zoho_client_id and self.zoho_client_secret.get_secret_value())

    @property
    def dev_login_enabled(self) -> bool:
        """Test-Anmeldung nur lokal und nur, solange kein Zoho-Client eingetragen ist."""
        return self.env == "dev" and not self.zoho_login_enabled


def pruefen(cfg: Settings) -> None:
    """Außerhalb der Entwicklung nicht mit Entwicklungswerten starten."""
    if cfg.env == "dev":
        return
    fehler = []
    if cfg.session_secret == DEV_SECRET:
        fehler.append("DOCUTAGO_SESSION_SECRET")
    if not cfg.database_url and cfg.db_passwort.get_secret_value() == DEV_DB_PASSWORT:
        fehler.append("POSTGRES_PASSWORD")
    if not cfg.zoho_login_enabled:
        fehler.append("DOCUTAGO_ZOHO_CLIENT_ID / DOCUTAGO_ZOHO_CLIENT_SECRET")
    if not cfg.zoho_redirect_uri.startswith("https://"):
        fehler.append("DOCUTAGO_ZOHO_REDIRECT_URI (muss mit https:// beginnen)")
    if not cfg.admin_panel_aktiv:
        fehler.append("AP_ACCESS_KEY (Schlüssel für das Admin-Panel)")
    if cfg.token_schluessel.get_secret_value() in ("", DEV_TOKEN_SCHLUESSEL):
        fehler.append("DOCUTAGO_TOKEN_SCHLUESSEL (Schlüssel für die gespeicherten Anmeldungen)")
    if cfg.qualitago_autolauf and not cfg.qualitago_autolauf.strip().lower().endswith("@" + cfg.allowed_domain):
        fehler.append(f"DOCUTAGO_QUALITAGO_AUTOLAUF (E-Mail @{cfg.allowed_domain} oder leer)")
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", cfg.qualitago_autolauf_zeit.strip()):
        fehler.append("DOCUTAGO_QUALITAGO_AUTOLAUF_ZEIT (Uhrzeit HH:MM, z. B. 07:00)")
    if fehler:
        raise RuntimeError(
            f"In Infisical ({cfg.env}) fehlen oder sind ungültig: {', '.join(fehler)} – siehe deploy/infisical-schluessel.txt"
        )


settings = Settings()
pruefen(settings)
