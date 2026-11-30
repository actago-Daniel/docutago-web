"""Einstellungen der Web-App, gelesen aus Umgebungsvariablen (Präfix DOCUTAGO_).

Lokal kommen die Werte aus der Datei .env im Projektordner (Vorlage: .env.example,
.env steht in .gitignore). Umgebungsvariablen gehen vor der .env, so setzt Docker
Compose im Container die Adressen von Datenbank und redis selbst.
Auf Staging und Produktion kommen alle Werte aus Infisical (E13); dort ist die
Test-Anmeldung aus.
"""

from __future__ import annotations

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "nur-lokal-nicht-verwenden"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOCUTAGO_", env_file=".env", extra="ignore")

    env: str = "dev"  # dev | staging | production
    # Standard = Start aus PyCharm (Dienste in Docker, Ports auf 127.0.0.1)
    database_url: str = "postgresql://docutago:docutago-dev@127.0.0.1:5432/docutago"
    redis_url: str = "redis://127.0.0.1:6379/0"
    session_secret: str = DEV_SECRET
    session_max_age_s: int = 8 * 3600
    allowed_domain: str = "actago.de"

    # Zoho-OAuth (Client-Typ "Server-based Applications" in der API Console, Rechenzentrum EU)
    zoho_client_id: str = ""
    zoho_client_secret: SecretStr = SecretStr("")
    zoho_redirect_uri: str = "http://127.0.0.1:8000/auth/zoho/callback"
    zoho_accounts_url: str = "https://accounts.zoho.eu"
    # Im Gerüst nur, was der Login braucht: Profil (Name, E-Mail) und der CRM-Benutzer.
    # Die vollständige Scope-Liste der .exe kommt in Phase 3 (Plan 4.1, Punkt 2).
    zoho_scopes: str = "AaaServer.profile.Read,ZohoCRM.users.READ"
    zoho_state_max_age_s: int = 600  # so lange darf die Anmeldung bei Zoho dauern
    http_timeout_s: int = 15

    @property
    def zoho_login_enabled(self) -> bool:
        return bool(self.zoho_client_id and self.zoho_client_secret.get_secret_value())

    @property
    def dev_login_enabled(self) -> bool:
        """Test-Anmeldung nur lokal und nur, solange kein Zoho-Client eingetragen ist (.env)."""
        return self.env == "dev" and not self.zoho_login_enabled


settings = Settings()

if settings.env != "dev" and settings.session_secret == DEV_SECRET:
    raise RuntimeError("DOCUTAGO_SESSION_SECRET muss außerhalb der Entwicklung gesetzt sein.")
if settings.env != "dev" and not settings.zoho_login_enabled:
    raise RuntimeError("DOCUTAGO_ZOHO_CLIENT_ID und DOCUTAGO_ZOHO_CLIENT_SECRET müssen gesetzt sein.")
if settings.env != "dev" and not settings.zoho_redirect_uri.startswith("https://"):
    raise RuntimeError("DOCUTAGO_ZOHO_REDIRECT_URI muss außerhalb der Entwicklung mit https:// beginnen.")
