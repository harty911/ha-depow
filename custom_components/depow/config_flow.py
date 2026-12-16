"""Config flow: the UI's "Add integration" wizard.

    user (menu) -+- scan (spinner) -+- pick_device -+
                 |                  +- nothing_found (menu: scan / manual)
                 +- manual <------------------------+---- dhcp (HA saw the device)
                      |
                      +- no local key? -> cloud -+
                      |                          |
                    entry <----------------------+

    reconfigure and reauth: for an entry that already exists
    options flow: its preferences ("Configure" button)
"""

import asyncio
from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import CannotConnect, DepowClient, InvalidAuth
from .cloud import REGIONS, CloudError, fetch_local_key
from .const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_LOG_EXCHANGES,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    PROTOCOL_VERSIONS,
)
from .discovery import DiscoveredDevice, discover

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
VERSION_SELECTOR = SelectSelector(SelectSelectorConfig(options=PROTOCOL_VERSIONS, mode=SelectSelectorMode.DROPDOWN))

# Only used by the "cloud" form, never saved in the entry
CONF_REGION = "region"
CONF_API_KEY = "api_key"
CONF_API_SECRET = "api_secret"

# One form per step: each key is a field, the selector picks the widget shown.
MANUAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_DEVICE_ID): str,
        vol.Optional(CONF_LOCAL_KEY): PASSWORD_SELECTOR,  # empty: go to the "cloud" step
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
OPTIONS_SCHEMA = vol.Schema({vol.Required(CONF_LOG_EXCHANGES, default=False): bool})
REAUTH_SCHEMA = vol.Schema({vol.Optional(CONF_LOCAL_KEY): PASSWORD_SELECTOR})
CLOUD_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_REGION, default="eu"): SelectSelector(
            SelectSelectorConfig(options=REGIONS, mode=SelectSelectorMode.DROPDOWN, translation_key="region")
        ),
        vol.Required(CONF_API_KEY): str,
        vol.Required(CONF_API_SECRET): PASSWORD_SELECTOR,
    }
)


class DepowConfigFlow(ConfigFlow, domain=DOMAIN):
    """`domain=DOMAIN` links this class to our integration.

    HA creates an instance of this class each time someone opens
    the wizard, and drops it at the end.
    """

    VERSION = 1  # version of the entry.data format (used by future migrations)

    def __init__(self) -> None:
        # What we remember from one step to the next
        self._scan_task: asyncio.Task[list[DiscoveredDevice]] | None = None
        self._devices: dict[str, DiscoveredDevice] = {}
        self._suggested: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Its presence adds the "Configure" button to the entry."""
        return DepowOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The "user" step: the one HA starts when you click Add.

        A menu: HA calls the async_step_<name> of the chosen option.
        """
        return self.async_show_menu(step_id="user", menu_options=["scan", "manual"])

    # --- Find the device on the network ---------------------------------------

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show a spinner while the scan runs. HA calls us again when it is done."""
        if self._scan_task is None:
            self._scan_task = self.hass.async_create_task(discover())
        if not self._scan_task.done():
            return self.async_show_progress(step_id="scan", progress_action="scan", progress_task=self._scan_task)

        configured = self._async_current_ids()
        self._devices = {d.device_id: d for d in self._scan_task.result() if d.device_id not in configured}
        self._scan_task = None
        return self.async_show_progress_done(next_step_id="pick_device" if self._devices else "nothing_found")

    async def async_step_nothing_found(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="nothing_found", menu_options=["scan", "manual"])

    async def async_step_pick_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._suggest(self._devices[user_input[CONF_DEVICE_ID]])
            return await self.async_step_manual()

        # Depow devices first: other Tuya devices answer too
        options = [
            SelectOptionDict(value=d.device_id, label=f"{'Depow' if d.is_depow else 'Tuya'} - {d.host}")
            for d in sorted(self._devices.values(), key=lambda d: not d.is_depow)
        ]
        selector = SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST))
        return self.async_show_form(
            step_id="pick_device", data_schema=vol.Schema({vol.Required(CONF_DEVICE_ID): selector})
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Started by HA: a MAC address listed in manifest.json joined the network."""
        # DHCP gives the IP address. The device ID comes from our own discovery.
        devices = await discover(wanted_host=discovery_info.ip)
        device = next((d for d in devices if d.host == discovery_info.ip and d.is_depow), None)
        if device is None:
            return self.async_abort(reason="not_depow_device")

        await self.async_set_unique_id(device.device_id)
        # Already configured, with another IP address? Update the entry: nothing to ask
        self._abort_if_unique_id_configured(updates={CONF_HOST: device.host})

        self._suggest(device)
        self.context["title_placeholders"] = {"name": f"Depow ({device.host})"}
        return await self.async_step_manual()

    def _suggest(self, device: DiscoveredDevice) -> None:
        """Fill the "manual" form with what we found: only the local key is missing."""
        self._suggested = {
            CONF_HOST: device.host,
            CONF_DEVICE_ID: device.device_id,
            CONF_PROTOCOL_VERSION: device.version,
        }

    # --- Create the entry -------------------------------------------------------

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The full form, empty or filled by the discovery.

        Called twice:
        1. user_input=None  -> show the form;
        2. user_input=dict  -> the user submitted, check it, create the entry.
        """
        errors: dict[str, str] = {}

        if user_input is not None:
            # Stable device identifier: prevents adding the same charger twice
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID], raise_on_progress=False)
            self._abort_if_unique_id_configured()

            if not user_input.get(CONF_LOCAL_KEY):
                self._suggested = user_input  # remember the rest of the form
                return await self.async_step_cloud()

            errors = await self._async_test(user_input)
            if not errors:
                return self.async_create_entry(title="Depow charger", data=user_input)

        # First display, or display again with the errors and what the user typed
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(MANUAL_SCHEMA, user_input or self._suggested),
            errors=errors,
        )

    async def async_step_cloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Get the local key from the Tuya cloud, then resume where we were."""
        errors: dict[str, str] = {}
        message = ""

        if user_input is not None:
            try:
                local_key = await self.hass.async_add_executor_job(
                    fetch_local_key,
                    user_input[CONF_REGION],
                    user_input[CONF_API_KEY],
                    user_input[CONF_API_SECRET],
                    self._suggested[CONF_DEVICE_ID],
                )
            except CloudError as err:
                errors["base"] = "cloud_error"
                message = str(err)
            else:
                # As if the user had typed the key in the previous form
                if self.source == SOURCE_REAUTH:
                    return await self.async_step_reauth_confirm({CONF_LOCAL_KEY: local_key})
                return await self.async_step_manual({**self._suggested, CONF_LOCAL_KEY: local_key})

        return self.async_show_form(
            step_id="cloud",
            data_schema=self.add_suggested_values_to_schema(CLOUD_SCHEMA, user_input),
            errors=errors,
            description_placeholders={"message": message},  # used by the text of cloud_error
        )

    # --- Maintain an existing entry ----------------------------------------------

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
            if not user_input.get(CONF_LOCAL_KEY):
                self._suggested = dict(entry.data)
                return await self.async_step_cloud()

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


class DepowOptionsFlow(OptionsFlowWithReload):
    """Preferences: saved in entry.options, apart from entry.data.

    "WithReload": HA reloads the entry after a change, so async_setup_entry
    reads the new options.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)  # here, it saves the options
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(OPTIONS_SCHEMA, self.config_entry.options),
        )
