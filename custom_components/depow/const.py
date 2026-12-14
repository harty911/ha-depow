"""Constantes partagées par les fichiers de l'intégration."""

DOMAIN = "depow"

# Clés des valeurs enregistrées dans la config entry (entry.data).
# CONF_HOST existe déjà dans homeassistant.const : on le réutilise.
CONF_DEVICE_ID = "device_id"
CONF_LOCAL_KEY = "local_key"
CONF_PROTOCOL_VERSION = "protocol_version"

DEFAULT_PROTOCOL_VERSION = "3.5"
PROTOCOL_VERSIONS = ["3.1", "3.3", "3.4", "3.5"]
