"""Serve the dashboard card: no file to copy, no resource to declare by hand."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_URL = f"/{DOMAIN}/depow-card.js"
CARD_FILE = Path(__file__).parent / "www" / "depow-card.js"


async def async_register_card(hass: HomeAssistant) -> None:
    """Publish the file at CARD_URL, and ask HA's pages to load it."""
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), cache_headers=False)])
    # The version in the URL makes browsers load the new file after an update
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
