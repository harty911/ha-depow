"""Config flow: the UI's "Add integration" wizard."""

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import CannotConnect, DepowClient, InvalidAuth
from .const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    PROTOCOL_VERSIONS,
)

_LOGGER = logging.getLogger(__name__)

LOCAL_KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
VERSION_SELECTOR = SelectSelector(SelectSelectorConfig(options=PROTOCOL_VERSIONS, mode=SelectSelectorMode.DROPDOWN))

# One form per step: each key is a field, the selector picks the widget shown.
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_DEVICE_ID): str,
        vol.Required(CONF_LOCAL_KEY): LOCAL_KEY_SELECTOR,
        vol.Required(CONF_PROTOCOL_VERSION, default=DEFAULT_PROTOCOL_VERSION): VERSION_SELECTOR,
    }
)
# No device ID here: another ID would be another charger, so another entry
RECONFIGURE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PROTOCOL_VERSION): VERSION_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_LOCAL_KEY): LOCAL_KEY_SELECTOR})


class DepowConfigFlow(ConfigFlow, domain=DOMAIN):
    """`domain=DOMAIN` links this class to our integration.

    HA creates an instance of this class each time someone opens
    the wizard, and drops it at the end.
    """

    VERSION = 1  # version of the entry.data format (used by future migrations)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The "user" step: the one HA starts when you click Add.

        Called twice:
        1. user_input=None  -> show the form;
        2. user_input=dict  -> the user submitted, check it, create the entry.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            # Stable device identifier: prevents adding the same charger twice
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()

            errors = await self._async_test(user_input)
            if not errors:
                return self.async_create_entry(title="Depow charger", data=user_input)

        # First display, or display again with the errors and what the user typed
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The user chose "Reconfigure" in the entry's menu."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = await self._async_test({**entry.data, **user_input})
            if not errors:
                # Update entry.data, reload the entry, close the wizard
                return self.async_update_reload_and_abort(entry, data_updates=user_input)

        return self.async_show_form(
            step_id="reconfigure",
            # First display: fill the form with the current values
            data_schema=self.add_suggested_values_to_schema(RECONFIGURE_SCHEMA, user_input or entry.data),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Started by HA, not by the user: the charger refused the local key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the new local key."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = await self._async_test({**entry.data, **user_input})
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)

        return self.async_show_form(step_id="reauth_confirm", data_schema=REAUTH_SCHEMA, errors=errors)

    async def _async_test(self, data: Mapping[str, Any]) -> dict[str, str]:
        """Check that we can really talk to the charger. Returns the form's errors."""
        client = DepowClient(
            data[CONF_HOST],
            data[CONF_DEVICE_ID],
            data[CONF_LOCAL_KEY],
            data[CONF_PROTOCOL_VERSION],
        )
        try:
            # get_status() blocks: run it in HA's thread pool (the executor)
            await self.hass.async_add_executor_job(client.get_status)
        except CannotConnect:
            return {"base": "cannot_connect"}
        except InvalidAuth:
            return {"base": "invalid_auth"}
        except Exception:
            _LOGGER.exception("Unexpected error while testing the connection")
            return {"base": "unknown"}
        return {}
