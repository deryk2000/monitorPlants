import paho.mqtt.client as mqtt
import threading
import curses
import time

# Define the sensor topics and friendly names
PLANT_SENSORS = [
    ('sensors/humidity0', 'Humidity'),
    ('sensors/sunlight0/ir', 'IR'),
    ('sensors/sunlight0/visible', 'Visible'),
    ('sensors/sunlight0/uv', 'UV'),
    ('sensors/moisture0', 'Moisture'),
]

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
        payload = msg.payload.decode(errors='ignore')
        # Find which plant this message belongs to
        for name, info in self.plants.items():
            ip = info['IP']
            if topic.startswith(ip + "/"):
                suffix = topic[len(ip) + 1:]
                for topic_suffix, sensor_name in PLANT_SENSORS:
                    if suffix == topic_suffix:
                        info[sensor_name] = payload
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
        headers = ['Plant', 'IP', 'Humidity', 'IR', 'Visible', 'UV', 'Moisture']
        col_positions = [0, 20, 35, 50, 65, 80, 95]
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
