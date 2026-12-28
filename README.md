# Depow for Home Assistant

[![CI](https://github.com/harty911/ha-depow/actions/workflows/ci.yml/badge.svg)](https://github.com/harty911/ha-depow/actions/workflows/ci.yml)

Control a Depow EV charger from Home Assistant, **over your local network**. The charger is a Tuya device ("dé EV Charger"), but once it is added, this integration no longer uses the Tuya cloud.

> Unofficial project, not affiliated with Depow or Tuya. It controls high-power equipment: use it at your own risk.

## What you get

| Type | Entities |
|---|---|
| Control | Start/stop charging, charging current (6–32 A), scheduled charging, schedule start and end |
| Measurements | Status, power, energy, voltage and current (L1), temperature |
| States | Vehicle connected, charging |

Changes sent by the charger show up right away: there is no polling delay. The energy sensor can be used in the Energy dashboard.

## Before you start

- The charger must already be paired with the **Smart Life** app.
- You need its **local key**. Either you already have it, or the integration can fetch it with the credentials of a free developer project on [iot.tuya.com](https://iot.tuya.com), linked to your Smart Life account. These credentials are used once and are not saved.

## Installation

With [HACS](https://hacs.xyz):

1. Open HACS, then the ⋮ menu, then *Custom repositories*.
2. Add `https://github.com/harty911/ha-depow` with the type *Integration*.
3. Install **Depow**, then restart Home Assistant.

Without HACS, copy `custom_components/depow` into the `custom_components` folder of your configuration, then restart.

## Setup

Go to *Settings → Devices & services → Add integration → Depow*.

1. Let it search the network, or enter the IP address and the device ID by hand.
2. Enter the local key, or leave it empty to fetch it from the Tuya cloud.

The search relies on network broadcasts. If Home Assistant runs in Docker, it needs `network_mode: host`.

If the charger gets a new IP address, use *Reconfigure*. If you pair it again in Smart Life, its local key changes and Home Assistant asks for the new one.

## Good to know

- **Turning off "Scheduled charging" starts charging immediately** if a vehicle is plugged in.
- Commands can take a few seconds to reach the charger.
- Tested on a single charger, on one phase, with firmware 2.6.0. Measurements of phases L2 and L3 are not exposed yet.

## Dashboard card

The integration comes with a card: edit a dashboard, choose *Add card*, then search for **Depow**. It shows the state of the charger, the power, and the actual current next to its setpoint, which you can change.

In YAML: `type: custom:depow-card`. With several chargers, pick one with the `device` option.

## Reporting a problem

Open an [issue](https://github.com/harty911/ha-depow/issues) and attach the diagnostics file (*Depow → ⋮ → Download diagnostics*). The local key and the device ID are removed from it.

To see the messages exchanged with the charger in the logs, turn on the option under *Depow → Configure*.

**Never share debug logs of `tinytuya`**: they can contain your local key and your Tuya credentials.

## Development

Docker is the only requirement.

```
docker compose -f dev/docker-compose.yml run --rm tests   # run the tests
docker compose -f dev/docker-compose.yml up -d            # Home Assistant on http://localhost:8123
```

The tests use a simulated charger: they never send anything to a real one.

### Publishing a version

Requires [uv](https://docs.astral.sh/uv/). First add the new version to the [Changelog](#changelog), then commit everything:

```
uvx bump-my-version bump patch   # 0.1.0 -> 0.1.1; or minor, or major
git push --follow-tags
```

The first command sets the new version in `manifest.json` and `.bumpversion.toml`, commits, and creates the tag `v0.1.1`. Pushing the tag makes the CI run the tests and create the GitHub release, which HACS then offers as an update.

To see what would change first, without touching anything: `uvx bump-my-version bump patch --dry-run -v`.

## Changelog

### 0.1.2 (2026-12-28)

- Fixed: the status could stay on "Paused" for hours while the car was charging (seen when the charge started as soon as the charger was powered on). The integration read the charger's text status, which does not follow every change. It now reads the numeric work state, and so do "Vehicle connected", "Charging" and the charge switch.
- Added: the "Charge finished" state, and the protection codes (overcurrent, earth fault…) shown as "Paused (error)".
- Changed: the "Stopped" state is now named "Charge finished", which is what the charger means by it.

### 0.1.1 (2026-12-24)

- Fixed: the integration could lose the charger for good, until Home Assistant was restarted, and ask for the local key although it had not changed. A brief network glitch can make the charger refuse the key once: the integration now keeps retrying, and only asks for a new key after about 8 minutes of refusals in a row. This applies both while running and at startup.

### 0.1.0 (2026-12-16)

- First release: local control and push updates, setup with network search and local key from the Tuya cloud, dashboard card, diagnostics.

## License

[MIT](LICENSE) for the code. The Depow logo belongs to its owner and is only used to identify the product.
