-- Qualitago-Tagesstände, die die Web-App selbst lädt (Q2).
-- daten: gzip-JSON im Format "docutago.qualitago.tagesstand" (core/qm/published_snapshot.py),
-- also dieselbe Datei, die der Nachtlauf der .exe in den DRACOON-Raum legt.
-- Es bleiben nur die letzten Stände (tagesstand.BEHALTEN), ältere werden beim Speichern gelöscht.
CREATE TABLE qualitago_tagesstand (
    id               BIGSERIAL PRIMARY KEY,
    stichtag         DATE        NOT NULL,
    erstellt         TIMESTAMPTZ NOT NULL,
    erstellt_von     TEXT        NOT NULL,
    verkaufsprojekte INTEGER     NOT NULL,
    kunden           INTEGER     NOT NULL,
    mit_dracoon      BOOLEAN     NOT NULL,
    daten            BYTEA       NOT NULL
);

CREATE INDEX qualitago_tagesstand_neueste ON qualitago_tagesstand (erstellt DESC);
