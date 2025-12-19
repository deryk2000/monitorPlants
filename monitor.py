import paho.mqtt.client as mqtt
import curses
import time

# Define the sensor topics and friendly names
PLANT_SENSORS = [
    ('sensors/humidity0', 'Humidity'),
    ('sensors/sunlight0/ir', 'IR'),
    ('sensors/sunlight0/visible', 'Visible'),
    ('sensors/sunlight0/uv', 'UV'),
    ('sensors/moisture0', 'Moisture'),
    ('sensors/temperature0', 'Temperature'),
]

# --- Value conversion / formatting ---
# The sensors often publish raw ADC/count values. These settings help turn them into
# human-friendly numbers with units. Adjust the calibration constants to your hardware.

# If your humidity topic already publishes percent (0-100), keep True.
HUMIDITY_PAYLOAD_IS_PERCENT = True

# Soil moisture is typically an ADC value. Calibrate DRY/WET once by observing the
# raw values in fully dry and fully wet soil.
MOISTURE_RAW_DRY = 850   # raw value when soil is dry  (example)
MOISTURE_RAW_WET = 350   # raw value when soil is wet  (example)

# Many UV sensors publish UV index * 100 (e.g., 315 -> 3.15). If yours already publishes
# UV index as a float, set this to False.
UV_PAYLOAD_IS_UV_INDEX_X100 = True

# Light sensor raw ranges vary. If you only have raw counts, we show a normalized %.
# Set to 65535 for 16-bit sensors, 1023 for 10-bit ADC, etc.
LIGHT_RAW_MAX = 65535


def _to_float(s: str):
    """Best-effort parse for payloads; returns None if not numeric."""
    try:
        return float(s.strip())
    except Exception:
        return None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _map_linear(value: float, in_min: float, in_max: float, out_min: float, out_max: float) -> float:
    if in_max == in_min:
        return out_min
    t = (value - in_min) / (in_max - in_min)
    return out_min + t * (out_max - out_min)


def format_measurement(sensor_name: str, payload: str) -> str:
    """Convert raw payloads into human-friendly strings with units."""
    v = _to_float(payload)
    if v is None:
        return payload  # keep as-is (e.g., JSON or unexpected)

    if sensor_name == 'Humidity':
        # Either already percent, or raw ADC mapped to %.
        if HUMIDITY_PAYLOAD_IS_PERCENT:
            pct = _clamp(v, 0.0, 100.0)
        else:
            pct = _clamp(_map_linear(v, 0.0, 1023.0, 0.0, 100.0), 0.0, 100.0)
        return f"{pct:.1f} %RH"

    if sensor_name == 'Moisture':
        # Map calibrated raw values to a moisture percentage.
        # Note: Depending on your sensor, the raw value might be inverted.
        pct = _map_linear(v, MOISTURE_RAW_DRY, MOISTURE_RAW_WET, 0.0, 100.0)
        pct = _clamp(pct, 0.0, 100.0)
        return f"{pct:.0f} % (raw {int(v)})"

    if sensor_name == 'UV':
        uv_index = (v / 100.0) if UV_PAYLOAD_IS_UV_INDEX_X100 else v
        uv_index = _clamp(uv_index, 0.0, 30.0)
        return f"UV {uv_index:.2f}"

    if sensor_name == 'Temperature':
        # Assume payload is °C. If your sensor publishes milli-degrees, divide by 1000 here.
        return f"{v:.1f} °C"

    if sensor_name in ('IR', 'Visible'):
        # If you don't have a proper lux conversion, a normalized percentage is at least interpretable.
        norm = _clamp(_map_linear(v, 0.0, float(LIGHT_RAW_MAX), 0.0, 100.0), 0.0, 100.0)
        return f"{norm:.0f} % (raw {int(v)})"

    # Fallback: show numeric with minimal formatting.
    return f"{v:.2f}"

def get_plants():
    """Prompt the user to input plants with names and IP addresses."""
    plants = []
    print("Enter plant details. Leave name empty to finish.")
    while True:
        name = input("Plant name: ").strip()
        if not name:
            break
        ip = input(f"IP address for {name}: ").strip()
        if not ip:
            print("IP address cannot be empty. Try again.")
            continue
        plants.append((name, ip))
    return plants

class PlantMonitor:
    """Monitors MQTT topics for multiple plants."""
    def __init__(self, plants, broker_host='localhost', broker_port=1883):
        # Initialize plant data structure
        self.plants = {
            name: {
                'IP': ip,
                'Humidity': None,
                'IR': None,
                'Visible': None,
                'UV': None,
                'Moisture': None,
                'Temperature': None,
            }
            for name, ip in plants
        }
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.client = mqtt.Client()
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc):
        # Subscribe to all relevant topics for each plant
        for name, info in self.plants.items():
            ip = info['IP']
            for topic_suffix, _ in PLANT_SENSORS:
                full_topic = f"{ip}/{topic_suffix}"
                client.subscribe(full_topic)

    def on_message(self, client, userdata, msg):
        # Parse the topic and update the corresponding sensor value
        topic = msg.topic
        payload = msg.payload.decode(errors='ignore').strip()
        # Find which plant this message belongs to
        for name, info in self.plants.items():
            ip = info['IP']
            if topic.startswith(ip + "/"):
                suffix = topic[len(ip) + 1:]
                for topic_suffix, sensor_name in PLANT_SENSORS:
                    if suffix == topic_suffix:
                        info[sensor_name] = format_measurement(sensor_name, payload)
                        break
                break

    def start(self):
        # Connect to MQTT broker and start a network thread
        self.client.connect(self.broker_host, self.broker_port)
        self.client.loop_start()

    def stop(self):
        # Stop the network thread and disconnect
        self.client.loop_stop()
        self.client.disconnect()

def draw_ui(stdscr, monitor):
    """Continuously draw and update the table in the terminal."""
    curses.curs_set(0)  # Hide cursor
    while True:
        stdscr.erase()
        # Print header
        headers = ['Plant', 'IP', 'Humidity', 'IR', 'Visible', 'UV', 'Moisture', 'Temperature']
        col_positions = [0, 20, 35, 50, 65, 80, 95, 115]
        for i, header in enumerate(headers):
            stdscr.addstr(0, col_positions[i], header, curses.A_BOLD)
        # Print each plant's data
        row = 1
        for name, info in monitor.plants.items():
            stdscr.addstr(row, col_positions[0], name)
            stdscr.addstr(row, col_positions[1], info['IP'])
            stdscr.addstr(row, col_positions[2], str(info['Humidity'] or ''))
            stdscr.addstr(row, col_positions[3], str(info['IR'] or ''))
            stdscr.addstr(row, col_positions[4], str(info['Visible'] or ''))
            stdscr.addstr(row, col_positions[5], str(info['UV'] or ''))
            stdscr.addstr(row, col_positions[6], str(info['Moisture'] or ''))
            stdscr.addstr(row, col_positions[7], str(info['Temperature'] or ''))
            row += 1
        stdscr.refresh()
        time.sleep(0.5)

def main():
    # Get plant information from user
    plants = get_plants()
    if not plants:
        print("No plants added. Exiting.")
        return

    # Prompt for broker details (optional)
    broker_host = input("MQTT broker host (default: localhost): ").strip() or 'localhost'
    try:
        broker_port_input = input("MQTT broker port (default: 1883): ").strip()
        broker_port = int(broker_port_input) if broker_port_input else 1883
    except ValueError:
        print("Invalid port, using default 1883.")
        broker_port = 1883

    # Initialize and start monitor
    monitor = PlantMonitor(plants, broker_host=broker_host, broker_port=broker_port)
    monitor.start()

    try:
        curses.wrapper(draw_ui, monitor)
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop()

if __name__ == '__main__':
    main()
