# HDL Buspro Integration for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

The **HDL Buspro** custom integration allows you to control and monitor your HDL Buspro / SmartBus home automation system from Home Assistant.

---

## Features

- **Light Platform**: Dimmable and non-dimmable light controls with symmetric 4.0-second state debouncing and optimistic state synchronization to prevent flickering.
- **Fan Platform**: Dimmable and non-dimmable fan controls, exposed correctly as Fans in Home Assistant and Google Assistant.
- **Switch Platform**: Relays and binary switches.
- **Cover Platform**: Curtain and blind support, with optional time-based positioning.
- **Climate Platform**:
  - **AC Control**: Control Air Conditioning units via DLP panel commands.
  - **Panel Heating**: Floor and wall heating zones of a control panel that handles several rooms.
  - **Floor Heating**: Modern support for HDL Floor Heating modules (e.g., `HDL-MFH06.432`) utilizing both legacy and float-based protocols.
  - **DLP Heating**: The built-in floor heating thermostat of DLP panels.
- **Sensors**: Temperature, humidity and illuminance (lux) readings from HDL sensors, with automatic temperature offset correction.
- **Binary Sensors**: Motion detection and Dry Contacts (e.g., `sb-dry-4z`) with automatic query type detection.

---

## Installation

1. Open **HACS** (Home Assistant Community Store) in your Home Assistant panel.
2. Go to **Integrations**, click the three dots in the top-right corner, and select **Custom repositories**.
3. Add the URL of your repository: `https://github.com/ashwarsadh/home_assistant_buspro/` with the category **Integration**.
4. Click **Download** on the newly added "HDL Buspro" integration.
5. Restart Home Assistant.
6. Navigate to **Settings > Devices & Services**, click **Add Integration**, search for **HDL Buspro**, and enter the IP gateway address and port number.

---

## Configuration

Add the platforms you wish to integrate into your `configuration.yaml`:

### Light Platform
```yaml
light:
  - platform: buspro
    running_time: 3
    devices:
      1.89.1:
        name: "Living Room Light"
        running_time: 5
      1.89.2:
        name: "Front Door Light"
        dimmable: false
```
* **running_time** *(int) (Optional)*: Default running time in seconds.
* **dimmable** *(boolean) (Optional)*: Set to `false` for non-dimmable/binary lights.

---

### Switch Platform
```yaml
switch:
  - platform: buspro
    devices:
      1.89.1:
        name: "Living Room Switch"
```

---

### Fan Platform
```yaml
fan:
  - platform: buspro
    devices:
      1.13.1:
        name: "Kitchen Exhaust Fan"
        dimmable: true
```

---

### Cover Platform
```yaml
cover:
  - platform: buspro
    devices:
      1.21.1:
        name: "Living Room Curtains"
        opening_time: 20
      1.21.2:
        name: "Living Room Shutters"
        adjustable: false
```
* **adjustable** *(bool) (Optional, default: true)*:
  * `true`: the cover can be set to a position. HDL doesn't report positions, so they are estimated from `opening_time`. To set one, the cover first closes fully and then opens part of the way; 0% and 100% are a plain close and open. Movement started outside Home Assistant is not tracked.
  * `false`: only open, close and stop. Home Assistant shows movement reported by the cover, including from wall buttons, and shows the state as unknown while it is stopped.
* **opening_time** *(int) (Optional, default: 20)*: The time in seconds it takes to completely open the cover. Only used when `adjustable` is true.

---

### Climate Platform

HDL has several ways to control climate, and a device only understands its own. Choose the `type` by the device that decides when to heat or cool:

| `type` | Device | `address` | HDL messages |
|---|---|---|---|
| `ac` (default) | AC on a control panel | `subnet.device` of the panel | `E3D8`–`E3DB`, without a zone |
| `panel_heating` | Heating zone on a control panel with several zones | `subnet.device.zone` of the panel | `E3D8`–`E3DB`, with a zone |
| `floor_heating` | Floor heating module | `subnet.device.channel` of the module | `1C5C`–`1C5F` |
| `dlp_heating` | Floor heating thermostat in a DLP panel | `subnet.device` of the panel | `1944`–`1947` |

```yaml
climate:
  - platform: buspro
    devices:
      # Air Conditioner via DLP Panel (defaults to type: ac)
      - address: 1.154
        name: "2nd Living Room AC"
        type: ac
        preset_modes:
          - away
          - home
          - sleep

      # Floor Heating Module Channel (e.g., bath, living room)
      - address: 1.207
        name: "Bath Floor Heating"
        type: floor_heating
        channel: 1
        preset_modes:
          - home
          - sleep
          - away

      # Heating zone 2 of a control panel
      - address: "1.30.2"
        name: "Bedroom Heating"
        type: panel_heating
        relay_address: "1.10.4"

      # Floor heating thermostat in a DLP panel
      - address: "1.31"
        name: "Hallway Heating"
        type: dlp_heating
```
* **type** *(string) (Optional)*: See the table above. Defaults to `ac`.
* **channel** *(int) (Optional)*: The zone or channel, if it is not part of `address`. `floor_heating` uses channel 1 if neither is given; `panel_heating` requires one of them.
* **relay_address** *(string) (Optional)*: The relay channel (`subnet.device.channel`) that opens the valve. Used to show whether the device is heating (or cooling) right now or idle.
* **sensor_address** *(string) (Optional)*: Only for `panel_heating`: a temperature sensor whose reading to show. Normally not needed: without it, the temperature that the panel shows for the zone is used, which can differ slightly from the sensor's own reading.
* **min_temp**, **max_temp** *(float) (Optional)*: The range that can be set. Defaults to 18–30 for `panel_heating` and to Home Assistant's own range for the others.
* **preset_modes** *(list) (Optional)*: Supported presets like `home` (Day), `sleep` (Night), `away` (Away). Not supported by `panel_heating`.

Put addresses in quotes: without them, YAML reads `1.10` as the number 1.1.

Notes on `panel_heating`:
* If the panel doesn't answer requests for the temperature of a zone, the thermometer inside the panel is used. That one is the same for every zone, so set `sensor_address` in that case.
* It sets whole degrees. Half degrees set on the panel are shown, but only if Home Assistant was running when they were set.
* It shows `cool` instead of `heat` while the panel reports that the zone is cooling. This has not been tested on a real system in cooling season.
* Changes made on the panel show up at once. Changes made by other controllers, and temperatures, can take until the next poll, every 2 minutes by default. Set `scan_interval` on the platform to change that.

---

### Sensor Platform
```yaml
sensor:
  - platform: buspro
    devices:
      - address: 1.73
        name: "Living Room Temp"
        type: temperature
        device: 8in1
      - address: 1.73
        name: "Living Room Lux"
        type: illuminance
      - address: "1.50"
        name: "Bedroom Humidity"
        type: humidity

      # The sensors inside a control panel
      - address: "1.30"
        name: "Living Room Temperature"
        type: temperature
        device: panel
      - address: "1.30"
        name: "Living Room Humidity"
        type: humidity
        device: panel
```
* **type** *(string) (Required)*: Set to `temperature`, `humidity`, or `illuminance`.
* **device** *(string) (Optional)*: Specify `8in1` or `12in1` to automatically subtract the `20` degree temperature offset used in raw HDL sensor status packets. Specify `panel` for the temperature and humidity measured by a control panel itself.

Humidity is never requested, only received, so after a restart it is unavailable until the first message arrives:
* Room sensors have to broadcast it by themselves (with operate code `E44B`).
* For a `panel`, another controller such as an MHRCU has to ask the panel for its sensor status (`1604`) regularly.

The temperature of a `panel` is requested every 2 minutes. Set `scan_interval` (in seconds) on the sensor to change that.

---

### Binary Sensor Platform (Motion & Dry Contacts)

Specifically optimized for dry contact modules such as the `sb-dry-4z`.

```yaml
binary_sensor:
  - platform: buspro
    devices:
      # 8in1 Motion Sensor
      - address: 1.73
        name: "Living Room Motion"
        type: motion
        device_class: motion

      # Dry Contact Sensors (e.g., a 4-zone dry-contact module)
      - address: 1.91.1
        name: "Living Room Window"
        type: dry_contact
        device_class: window
      - address: 1.91.2
        name: "Bedroom Window"
        type: dry_contact
        device_class: window
      - address: 1.91.3
        name: "Back Door"
        type: dry_contact
        device_class: door
      - address: 1.91.4
        name: "Garage Door"
        type: dry_contact
        device_class: garage_door
```
* **type** *(string) (Required)*: Set to `motion`, `universal_switch`, `single_channel`, or `dry_contact`.
* **device_class** *(string) (Optional)*: The Home Assistant device class (e.g., `window`, `door`, `garage_door`, `motion`).

---

## Services

This integration exposes standard services to allow custom scripts and automation to send raw commands onto your HDL network.

### Sending an Arbitrary Message
```yaml
service: buspro.send_message
data:
  address: [1, 74]
  operate_code: [4, 78]
  payload: [1, 100, 0, 3]
```

### Activating a Scene
```yaml
service: buspro.activate_scene
data:
  address: [1, 74]
  scene_address: [3, 5]
```

### Setting a Universal Switch
```yaml
service: buspro.set_universal_switch
data:
  address: [1, 74]
  switch_number: 100
  status: 1
```

---

## License

This project is licensed under the MIT License.
