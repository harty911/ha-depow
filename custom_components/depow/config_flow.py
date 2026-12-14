"""Config flow : l'assistant « Ajouter une intégration » de l'interface."""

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

from .const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    PROTOCOL_VERSIONS,
)

# Le formulaire : chaque clé est un champ, le selector choisit le widget affiché.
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
    """`domain=DOMAIN` relie cette classe à notre intégration.

    HA crée une instance de cette classe chaque fois que quelqu'un ouvre
    l'assistant, et la jette à la fin.
    """

    VERSION = 1  # version du format de entry.data (sert aux migrations futures)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Étape « user » : celle que HA lance quand on clique sur Ajouter.

        Appelée deux fois :
        1. user_input=None  -> on affiche le formulaire ;
        2. user_input=dict  -> l'utilisateur a validé, on crée l'entry.
        """
        if user_input is not None:
            # Identifiant stable de l'appareil : interdit d'ajouter deux fois la même borne
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()

            # Pas encore de vérification de connexion : ce sera l'étape 4.
            return self.async_create_entry(title="Borne Depow", data=user_input)

        return self.async_show_form(step_id="user", data_schema=USER_SCHEMA)
