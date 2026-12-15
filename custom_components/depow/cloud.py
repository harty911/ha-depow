"""Read the local key from the Tuya cloud.

Used ONCE, while adding the device. After that, the integration only talks
to the charger on the local network.
"""

import requests
import tinytuya

# Data centers, as named by tinytuya. A Tuya project belongs to one of them.
REGIONS = ["eu", "eu-w", "us", "us-e", "cn", "in", "sg"]


class CloudError(Exception):
    """The cloud refused. The text is Tuya's own message."""


def fetch_local_key(region: str, api_key: str, api_secret: str, device_id: str) -> str:
    """Blocking: HA runs it in its executor."""
    try:
        cloud = tinytuya.Cloud(apiRegion=region, apiKey=api_key, apiSecret=api_secret)  # logs in
        if cloud.error:
            raise CloudError(cloud.error.get("Payload"))
        answer = cloud.cloudrequest(f"/v1.0/devices/{device_id}")
    except requests.RequestException as err:
        raise CloudError("Tuya cloud not reachable") from err

    if not answer or not answer.get("success"):
        raise CloudError((answer or {}).get("msg", "no answer"))
    return answer["result"]["local_key"]
