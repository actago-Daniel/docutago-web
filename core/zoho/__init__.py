"""Zoho-Anbindung im Kern: Client (aus der .exe), Token-Erneuerung und die Sitzung für den Ladecode.

* ``client.ZohoCRM``          – wörtlich aus der .exe (util/zoho_client.py), nur Importe angepasst
* ``auth``                    – Token-Erneuerung ohne fest eingebauten Client (Werte aus Infisical)
* ``sitzung.ZohoSitzung``     – ersetzt das „Parent“-Objekt (Hauptfenster) der .exe, holt Tokens über den TokenStore
* ``sitzung.ZohoTokenSpeicher`` – TokenStore für Zoho im Arbeitsspeicher (Refresh-Token → Access-Token)
"""
