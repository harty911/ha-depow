"""Constants shared by the integration's files."""

DOMAIN = "depow"

# Keys of the values stored in the config entry (entry.data).
# CONF_HOST already exists in homeassistant.const: we reuse it.
CONF_DEVICE_ID = "device_id"
CONF_LOCAL_KEY = "local_key"
CONF_PROTOCOL_VERSION = "protocol_version"

# Key of the preference stored in entry.options
CONF_LOG_EXCHANGES = "log_exchanges"

DEFAULT_PROTOCOL_VERSION = "3.5"
PROTOCOL_VERSIONS = ["3.1", "3.3", "3.4", "3.5"]
