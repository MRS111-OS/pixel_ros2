#!/usr/bin/env python3

import math
import subprocess
import time

import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import BatteryState

from luma.core.interface.serial import i2c
from luma.oled.device import sh1106

from PIL import Image, ImageDraw, ImageFont

# -------------------------------------------------
# OLED Setup
# -------------------------------------------------

# Change address to 0x3D if required
serial = i2c(port=1, address=0x3C)

# SH1106 128x64 OLED
device = sh1106(serial)

width = device.width
height = device.height

# Create image buffer
image = Image.new("1", (width, height))
draw = ImageDraw.Draw(image)

# -------------------------------------------------
# Font Setup (~10% smaller)
# -------------------------------------------------

try:
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        9
    )
except:
    font = ImageFont.load_default()

# -------------------------------------------------
# Layout
# -------------------------------------------------

left_margin = 2
top_margin = 1
line_spacing = 12

# -------------------------------------------------
# Helper Functions
# -------------------------------------------------

def get_wifi_ssid():
    try:
        ssid = subprocess.check_output(
            "iwgetid -r",
            shell=True
        ).decode().strip()

        return "  WIFI: " + (
            ssid.upper() if ssid else "NO NETWORK"
        )

    except:
        return "  WIFI: ERROR"


def get_ip():
    try:
        ip = subprocess.check_output(
            "ip -4 addr show wlan0 | awk '/inet / {print $2}' | cut -d/ -f1",
            shell=True
        ).decode().strip()

        return "  IP: " + (
            ip if ip else "NO IP"
        )

    except:
        return "  IP: ERROR"


def get_memory():

    try:
        meminfo = {}

        with open("/proc/meminfo") as f:
            for line in f:
                key, value = line.split(":")
                meminfo[key] = int(value.split()[0])

        total = meminfo["MemTotal"] // 1024
        available = meminfo["MemAvailable"] // 1024

        used = total - available
        percent = (used / total) * 100

        return f"  MEM:{used}/{total}MB {percent:.0f}%"

    except:
        return "  MEM: ERROR"


# -------------------------------------------------
# CPU Usage
# -------------------------------------------------

def read_cpu_times():

    with open("/proc/stat", "r") as f:
        values = list(map(int, f.readline().split()[1:]))

    idle = values[3]
    total = sum(values)

    return idle, total


def get_cpu_usage(prev_idle, prev_total):

    idle, total = read_cpu_times()

    idle_delta = idle - prev_idle
    total_delta = total - prev_total

    if total_delta == 0:
        usage = 0.0
    else:
        usage = 100 * (
            1 - idle_delta / total_delta
        )

    return f"CPU:{usage:.0f}%", idle, total


# -------------------------------------------------
# Temperature
# -------------------------------------------------

def get_temperature():

    try:
        with open(
            "/sys/class/thermal/thermal_zone0/temp",
            "r"
        ) as f:

            temp_raw = int(f.read().strip())

        temp_c = temp_raw / 1000.0

        return f"T:{temp_c:.1f}C"

    except:
        return "T:ERR"


# -------------------------------------------------
# Main Loop
# -------------------------------------------------

class OledDisplay(Node):
    def __init__(self):
        super().__init__("oled_display")
        self.latest_battery = None
        self.prev_idle, self.prev_total = read_cpu_times()
        self.create_subscription(
            BatteryState,
            "/battery_state",
            self.on_battery_state,
            QoSProfile(
                depth=1,
                reliability=ReliabilityPolicy.BEST_EFFORT,
                durability=DurabilityPolicy.VOLATILE,
            ),
        )
        self.create_timer(1.0, self.refresh_display, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def on_battery_state(self, msg):
        self.latest_battery = (msg, time.monotonic())

    def battery_text(self):
        if self.latest_battery is None:
            return "B: --%"

        msg, received_at = self.latest_battery
        percentage = msg.percentage
        if (
            time.monotonic() - received_at >= 5.0
            or not msg.present
            or not math.isfinite(percentage)
            or not 0.0 <= percentage <= 1.0
        ):
            return "B: --%"

        percent = max(0, min(100, math.floor(percentage * 100 + 0.5)))
        return f"B: {percent}%"

    def refresh_display(self):
        # Clear framebuffer
        draw.rectangle(
            (0, 0, width, height),
            outline=0,
            fill=0
        )

        # Read system data
        network = get_wifi_ssid()
        ip = get_ip()
        mem = get_memory()

        cpu, self.prev_idle, self.prev_total = get_cpu_usage(
            self.prev_idle,
            self.prev_total
        )

        temp = get_temperature()

        # Draw lines
        draw.text(
            (left_margin, top_margin),
            network,
            font=font,
            fill=255
        )

        draw.text(
            (left_margin, top_margin + line_spacing),
            ip,
            font=font,
            fill=255
        )

        draw.text(
            (left_margin, top_margin + line_spacing * 2),
            mem,
            font=font,
            fill=255
        )

        draw.text(
            (left_margin, top_margin + line_spacing * 3),
            "  " + cpu + " " + temp,
            font=font,
            fill=255
        )

        draw.text(
            (left_margin, top_margin + line_spacing * 4),
            "  " + self.battery_text(),
            font=font,
            fill=255
        )

        # Update OLED
        device.display(image)


def main():
    rclpy.init()
    node = OledDisplay()
    try:
        node.refresh_display()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
