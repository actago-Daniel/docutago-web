"""DRACOON-Anbindung im Kern.

* ``client.DracoonClient``          – wörtlich aus der .exe (util/dracoon_client.py)
* ``sitzung.DracoonSitzungsClient`` – derselbe Client, holt sein Token aber bei jeder
                                      Anfrage über den Port ``TokenStore`` (Anmeldung je Nutzer)

Die Anmeldung selbst (``util/dracoon_login.py`` der .exe: lokaler Empfänger,
Browser, Keyring) wird nicht übernommen – im Web meldet sich jeder Nutzer über die
Web-App bei DRACOON an (Phase 3, gleicher OAuth-Client wie die .exe).
"""
