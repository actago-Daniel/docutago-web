-- Gespeicherte Anmeldungen je Person und Dienst (Zoho, später DRACOON).
-- Tokens nur verschlüsselt (web/app/verschluesselung.py), Schlüssel in Infisical.
CREATE TABLE oauth_tokens (
    email          TEXT        NOT NULL,
    dienst         TEXT        NOT NULL CHECK (dienst IN ('zoho', 'dracoon')),
    refresh_token  BYTEA       NOT NULL,
    access_token   BYTEA,
    access_bis     TIMESTAMPTZ,
    scopes         TEXT        NOT NULL DEFAULT '',
    angelegt       TIMESTAMPTZ NOT NULL DEFAULT now(),
    aktualisiert   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (email, dienst)
);
