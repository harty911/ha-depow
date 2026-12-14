"""Config flow: the UI's "Add integration" wizard."""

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

# The form: each key is a field, the selector picks the widget shown.
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_DEVICE_ID): str,
        vol.Required(CONF_LOCAL_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        vol.Required(CONF_PROTOCOL_VERSION, default=DEFAULT_PROTOCOL_VERSION): SelectSelector(
            SelectSelectorConfig(options=PROTOCOL_VERSIONS, mode=SelectSelectorMode.DROPDOWN)
        ),
    }
)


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

            # Check that we can really talk to the charger before saving anything.
            client = DepowClient(
                user_input[CONF_HOST],
                user_input[CONF_DEVICE_ID],
                user_input[CONF_LOCAL_KEY],
                user_input[CONF_PROTOCOL_VERSION],
            )
            try:
                # get_status() blocks: run it in HA's thread pool (the executor)
                await self.hass.async_add_executor_job(client.get_status)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected error while testing the connection")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(title="Depow charger", data=user_input)
            finally:
                await self.hass.async_add_executor_job(client.close)

        # First display, or display again with the errors and what the user typed
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )
