"""Docutago Web – Gerüst (Phase 1, P1-07 und P1-07b), eigenständiges Projekt neben der .exe.

Zeigt, dass die Bausteine der Zielarchitektur zusammenspielen:
- FastAPI mit serverseitig gerenderten Seiten (Jinja2) und HTMX
- Anmeldung über Zoho-OAuth mit Sitzung (P1-07b, Plan 4.1); die Test-Anmeldung
  gibt es nur noch lokal, solange kein Zoho-Client eingetragen ist
- Rechte aus dem Admin-Panel (P0-02a, web/app/rechte.py): bei der Anmeldung und bei
  jedem geschützten Zugriff, Stufe lesen < bearbeiten < verwalten
- PostgreSQL und redis (Prüfung unter /health)
- Hintergrundjob über redis/RQ mit Fortschrittsanzeige
- Startseite als Übersicht der Module wie in der .exe (web/app/module.py); Rechte,
  Test-Job und /health liegen auf der Seite /system
- Zoho-Anmeldung dauerhaft und verschlüsselt gespeichert (web/app/tokenspeicher.py),
  Datenbank-Migrationen beim Start (web/app/datenbank.py)

Wichtig (siehe Plan, E2): Routen sind normale `def`-Funktionen. FastAPI führt
sie im Thread-Pool aus, blockierende Aufrufe halten so nicht den ganzen Server an.
"""

from __future__ import annotations

import html
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
import redis
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from starlette.middleware.sessions import SessionMiddleware

from . import datenbank, module, rechte, tokenspeicher, zoho_oauth
from .jobs import demo_job
from .settings import settings

LOGGER = logging.getLogger("docutago.web")

@asynccontextmanager
async def lebenszyklus(_app: FastAPI):
    """Beim Start: fehlende Datenbank-Migrationen anwenden.

    Lokal (dev) startet die App auch ohne Datenbank (nur eine Warnung); auf Test und
    Live bricht der Start ab – dann meldet /health bzw. deploy.sh den Fehler.
    """
    try:
        neu = datenbank.migrieren(settings.datenbank_url)
        if neu:
            LOGGER.info("Datenbank-Migrationen angewendet: %s", ", ".join(neu))
    except Exception as exc:
        if settings.env != "dev":
            raise
        LOGGER.warning("Datenbank nicht erreichbar, Migrationen übersprungen (nur lokal erlaubt): %s", exc)
    yield


app = FastAPI(title="Docutago Web", docs_url=None if settings.env != "dev" else "/docs", lifespan=lebenszyklus)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie="docutago_session",
    max_age=settings.session_max_age_s,
    same_site="lax",  # lax reicht: der Rücksprung von Zoho ist eine normale GET-Navigation
    https_only=settings.env != "dev",
)

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")  # htmx liegt lokal, kein CDN
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
# Für den Balken „TESTUMGEBUNG“ (DOCUTAGO_ENV=staging), als Funktion, damit Tests umschalten können
templates.env.globals["umgebung"] = lambda: settings.env
redis_conn = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=3, socket_timeout=5)
queue_fast = Queue("schnell", connection=redis_conn)

VIEW_NAMEN = {v.key: v.label for v in rechte.VIEWS}


# ---------------------------------------------------------------- Rechte

class KeinZugriff(Exception):
    """Wird zur Seite „Kein Zugriff“ (403) bzw. „Rechteprüfung nicht möglich“ (503)."""

    def __init__(self, status: int, titel: str, text: str):
        super().__init__(text)
        self.status, self.titel, self.text = status, titel, text


@app.exception_handler(KeinZugriff)
def kein_zugriff_seite(request: Request, exc: KeinZugriff):
    if request.headers.get("HX-Request"):  # HTMX-Anfrage: nur eine Meldung statt ganzer Seite
        return HTMLResponse(f'<p class="fehler">{html.escape(exc.text)}</p>', status_code=exc.status)
    return templates.TemplateResponse(
        request, "kein_zugriff.html",
        {"user": current_user(request), "titel": exc.titel, "text": exc.text},
        status_code=exc.status,
    )


def rechte_holen(email: str) -> dict[str, str]:
    """Rechte aus dem Panel; Fehler werden zu KeinZugriff (geschlossen ausfallen)."""
    try:
        return rechte.rechte_von(email, settings)
    except rechte.PersonUnbekannt as exc:
        raise KeinZugriff(403, "Kein Zugriff", str(exc)) from exc
    except rechte.PanelNichtErreichbar as exc:
        raise KeinZugriff(503, "Rechteprüfung nicht möglich",
                          f"{exc} Ohne Rechteprüfung gibt es keinen Zugriff – bitte später erneut versuchen.") from exc


def recht_fehlt_text(view: str, stufe: str) -> str:
    return (f"Dir fehlt im Admin-Panel das Recht „{VIEW_NAMEN.get(view, view)}“ "
            f"(mindestens „{stufe}“). Bitte bei der Verwaltung anfragen.")


def pruefe_recht(request: Request, view: str, stufe: str = "lesen") -> tuple[dict, dict[str, str]]:
    """Angemeldet und Recht vorhanden? Gibt (Benutzer, Rechte) zurück."""
    user = require_user(request)
    vorhanden = rechte_holen(user["email"])
    if not rechte.darf(vorhanden, view, stufe):
        raise KeinZugriff(403, "Kein Zugriff", recht_fehlt_text(view, stufe))
    return user, vorhanden


def anmelden_erlaubt(email: str) -> str | None:
    """Prüfung bei der Anmeldung. None = erlaubt, sonst Fehlermeldung für die Login-Seite."""
    try:
        vorhanden = rechte.rechte_von(email, settings)
    except rechte.RechteFehler as exc:
        return str(exc)
    if not rechte.darf(vorhanden, "docutago", "lesen"):
        return recht_fehlt_text("docutago", "lesen")
    return None


# ---------------------------------------------------------------- Hilfen

def current_user(request: Request) -> dict | None:
    return request.session.get("user")


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Nicht angemeldet")
    return user


def zoho_status(email: str) -> bool | None:
    """True = Zoho-Anmeldung gespeichert, False = nicht gespeichert, None = Datenbank nicht erreichbar."""
    try:
        return tokenspeicher.verbunden(settings, email)
    except Exception as exc:  # noqa: BLE001 - Anzeige darf die Seite nicht verhindern
        LOGGER.warning("Zoho-Status für %s nicht lesbar: %s", email, exc)
        return None


def render_login(request: Request, fehler: str | None = None, status_code: int = 200):
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "dev_login": settings.dev_login_enabled,
            "zoho_login": settings.zoho_login_enabled,
            "fehler": fehler,
        },
        status_code=status_code,
    )


@app.get("/health")
def health() -> JSONResponse:
    """Für Uptime Kuma: 200 nur, wenn Datenbank und redis erreichbar sind."""
    status = {"datenbank": False, "redis": False}
    try:
        with psycopg.connect(settings.datenbank_url, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
        status["datenbank"] = True
    except Exception:
        pass
    try:
        status["redis"] = bool(redis_conn.ping())
    except Exception:
        pass
    return JSONResponse(status, status_code=200 if all(status.values()) else 503)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """Übersicht wie das Hauptfenster der .exe: eine Kachel je Modul, nur mit Recht sichtbar."""
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    user, vorhanden = pruefe_recht(request, "docutago", "lesen")
    return templates.TemplateResponse(request, "index.html", {
        "user": user,
        "kacheln": module.kacheln(vorhanden),
        "zoho_gespeichert": zoho_status(user["email"]) if user.get("quelle") == "zoho" else None,
    })


@app.get("/system", response_class=HTMLResponse)
def system(request: Request):
    """Systemprüfung: eigene Rechte, Test-Job im Worker, Verweis auf /health."""
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    user, vorhanden = pruefe_recht(request, "docutago", "lesen")
    meine_rechte = [(v.label, vorhanden[v.key]) for v in rechte.VIEWS if v.key in vorhanden]
    return templates.TemplateResponse(request, "system.html", {
        "user": user,
        "meine_rechte": meine_rechte,
        "darf_jobs": rechte.darf(vorhanden, "docutago", "bearbeiten"),
        "panel_aktiv": settings.admin_panel_aktiv,
        "zoho_gespeichert": zoho_status(user["email"]) if user.get("quelle") == "zoho" else None,
        "meldung": request.session.pop("meldung", None),
    })


@app.post("/system/zoho-trennen")
def zoho_trennen(request: Request):
    """Gespeicherte Zoho-Anmeldung löschen und den Refresh-Token an Zoho zurückgeben."""
    user, _ = pruefe_recht(request, "docutago", "lesen")
    try:
        geloescht = tokenspeicher.trennen(settings, user["email"],
                                          widerrufen=lambda token: zoho_oauth.revoke(settings, token))
        request.session["meldung"] = ("Die gespeicherte Zoho-Anmeldung wurde gelöscht. Beim nächsten Login "
                                      "fragt Zoho einmal nach deiner Zustimmung." if geloescht
                                      else "Es war keine Zoho-Anmeldung gespeichert.")
    except Exception as exc:  # noqa: BLE001
        LOGGER.error("Zoho-Anmeldung von %s nicht gelöscht: %s", user["email"], exc)
        request.session["meldung"] = "Die Zoho-Anmeldung konnte gerade nicht gelöscht werden. Bitte später erneut versuchen."
    return RedirectResponse("/system", status_code=303)


# ---------------------------------------------------------------- Anmeldung

@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return render_login(request)


@app.post("/login", response_class=HTMLResponse)
def login(request: Request, email: str = Form(...)):
    """Test-Anmeldung, nur lokal und nur ohne eingetragenen Zoho-Client."""
    if not settings.dev_login_enabled:
        raise HTTPException(status_code=404)
    email = email.strip().lower()
    if not email.endswith("@" + settings.allowed_domain):
        return render_login(request, f"Nur Adressen @{settings.allowed_domain} sind erlaubt.", 400)
    fehler = anmelden_erlaubt(email)
    if fehler:
        return render_login(request, fehler, 403)
    request.session.clear()  # keine alte Sitzung weiterverwenden
    request.session["user"] = {"email": email, "name": email.split("@")[0], "quelle": "test"}
    return RedirectResponse("/", status_code=303)


@app.get("/auth/zoho/login")
def zoho_login(request: Request, zustimmung: bool = False):
    """Leitet zu Zoho weiter. `state` liegt in der Sitzung und wird im Callback geprüft.

    ``zustimmung=1``: Zoho fragt die Person erneut und gibt dann einen Refresh-Token heraus.
    """
    if not settings.zoho_login_enabled:
        raise HTTPException(status_code=404)
    state = zoho_oauth.new_state()
    request.session["zoho_state"] = state
    return RedirectResponse(zoho_oauth.authorize_url(settings, state["value"], zustimmung=zustimmung), status_code=303)


@app.get("/auth/zoho/callback", response_class=HTMLResponse)
def zoho_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if not settings.zoho_login_enabled:
        raise HTTPException(status_code=404)

    # state immer verbrauchen, damit ein Rücksprung nur einmal gilt
    stored_state = request.session.pop("zoho_state", None)
    if not zoho_oauth.state_is_valid(stored_state, state, settings.zoho_state_max_age_s):
        return render_login(request, "Die Anmeldung ist abgelaufen oder ungültig. Bitte erneut anmelden.", 400)
    if error:
        text = "Du hast den Zugriff bei Zoho abgelehnt." if error == "access_denied" else f"Zoho meldet: {error}"
        return render_login(request, text, 400)
    if not code:
        return render_login(request, "Zoho hat keinen Anmelde-Code gesendet.", 400)

    try:
        zoho_oauth.check_accounts_server(settings, request.query_params.get("accounts-server"))
        tokens = zoho_oauth.exchange_code(settings, code)
        user = zoho_oauth.fetch_user(settings, tokens)
    except zoho_oauth.ZohoLoginError as exc:
        LOGGER.warning("Zoho-Login fehlgeschlagen: %s", exc)
        return render_login(request, str(exc), 400)

    # Rechte aus dem Admin-Panel: ohne „Docutago“ (lesen) keine Anmeldung
    fehler = anmelden_erlaubt(user.email)
    if fehler:
        LOGGER.info("Zoho-Login ohne Recht abgewiesen: %s", user.email)
        return render_login(request, fehler, 403)

    # Anmeldung verschlüsselt speichern (Refresh-Token), damit die Web-App später im
    # Hintergrund in Zoho lesen kann. Fehlt der Refresh-Token, einmal mit Zustimmung neu.
    try:
        ergebnis = tokenspeicher.anmeldung_speichern(
            settings, user.email, tokens, widerrufen=lambda token: zoho_oauth.revoke(settings, token))
    except Exception as exc:  # noqa: BLE001 - Login klappt trotzdem, Module zeigen dann „nicht verbunden“
        LOGGER.error("Zoho-Anmeldung von %s nicht gespeichert: %s", user.email, exc)
        ergebnis = tokenspeicher.GESPEICHERT
    if ergebnis == tokenspeicher.ZUSTIMMUNG_NOETIG:
        if request.session.pop("zoho_zustimmung_versucht", False):
            return render_login(request, "Zoho hat keine dauerhafte Anmeldung herausgegeben. Bitte erneut "
                                         "anmelden und bei Zoho auf „Akzeptieren“ klicken.", 400)
        request.session["zoho_zustimmung_versucht"] = True
        return RedirectResponse("/auth/zoho/login?zustimmung=1", status_code=303)

    request.session.clear()  # neue Sitzung nach dem Login (Schutz vor Session Fixation)
    request.session["user"] = {
        "email": user.email,
        "name": user.name,
        "zuid": user.zuid,
        "crm_user_id": user.crm_user_id,
        "quelle": "zoho",
    }
    LOGGER.info("Zoho-Login: %s", user.email)
    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------------------------------------------------------------- Test-Job

@app.post("/jobs/demo", response_class=HTMLResponse)
def start_demo_job(request: Request):
    user, _ = pruefe_recht(request, "docutago", "bearbeiten")
    job = queue_fast.enqueue(demo_job, 10, job_timeout=60, meta={"user": user["email"]})
    return templates.TemplateResponse(request, "job.html", {"job_id": job.id, "progress": 0,
                                                            "text": "wartet auf den Worker …",
                                                            "fertig": False, "ergebnis": None})


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_status(request: Request, job_id: str):
    user, _ = pruefe_recht(request, "docutago", "lesen")
    try:
        job = Job.fetch(job_id, connection=redis_conn)
    except NoSuchJobError:
        raise HTTPException(status_code=404) from None
    if job.meta.get("user") != user["email"]:  # fremde Jobs gibt es für niemanden
        raise HTTPException(status_code=404)
    status = job.get_status()
    fertig = status in ("finished", "failed", "stopped", "canceled")
    ergebnis = job.return_value() if status == "finished" else (f"Fehler: {status}" if fertig else None)
    return templates.TemplateResponse(request, "job.html", {
        "job_id": job.id,
        "progress": job.meta.get("progress", 0),
        "text": job.meta.get("text", "wartet auf den Worker …"),
        "fertig": fertig,
        "ergebnis": ergebnis,
    })
