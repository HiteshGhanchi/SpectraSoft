"""
Task 2 - env_read
==================
Reads three environmental sensors via the microcontroller:
  - Element 46  (0x2D) : VAC I/P (vacuum input)
  - Element 47  (0x2E) : Temp I/P (temperature input)
  - Element 48  (0x2F) : Mains V  (mains voltage)

Sequence for EACH sensor:
  1. Send  O,A,<element_code>        (select element)
  2. Wait  100 ms                    (mux/signal settle)
  3. Send  O,A,7C                    (ADC trigger command 1 -- hardcoded)
  4. Wait  10 ms                     (between the two ADC triggers)
  5. Send  O,A,3C                    (ADC trigger command 2 -- hardcoded)
  6. Wait  100 ms                    (uC performs ADC conversion, sends D,<value>)
  7. Read  D,<value>                 (12-bit result, timeout 5 s)
  8. Store the 12-bit value (0-4095)

Results are appended to env_readings.csv with a timestamp column.
All commands and responses are logged to env_read.log.
"""

import time
import csv
import os
from datetime import datetime

# ============================================================================
# CONSTANTS
# ============================================================================
ADC_CMD_1   = "O,A,7C"   # First ADC trigger  (0x7C) -- hardcoded, do not change
ADC_CMD_2   = "O,A,3C"   # Second ADC trigger (0x3C) -- hardcoded, do not change

# Timing
ELEM_SELECT_DELAY = 0.100  # 100 ms after element select -- allow mux to settle
ADC_INTER_DELAY   = 0.010  # 10 ms between 7C and 3C ADC trigger commands
ADC_SETTLE_DELAY  = 0.100  # 100 ms after 3C -- give uC time to complete ADC read
READ_TIMEOUT      = 5.0    # Max seconds to wait for D,<value> response

CSV_FILE = "env_readings.csv"
LOG_FILE = "env_read.log"

# Sensor definitions: (human name, hex element code as integer)
SENSORS = [
    ("VAC_IP",   0x2D),   # Element 46
    ("TEMP_IP",  0x2E),   # Element 47
    ("MAINS_V",  0x2F),   # Element 48
]

CSV_HEADERS = ["timestamp", "VAC_IP", "TEMP_IP", "MAINS_V"]


# ============================================================================
# LOGGING
# ============================================================================

def _log(log_fh, direction, message):
    """Write a timestamped entry to the log file and print to console."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    arrow = ">>" if direction == "TX" else "<<"
    line = f"[{ts}] {arrow} {message}"
    print(f"  {line}")
    log_fh.write(line + "\n")
    log_fh.flush()


# ============================================================================
# LOW-LEVEL HELPERS
# ============================================================================

def _send_command(conn, cmd, log_fh):
    """Transmit a command string followed by CR+LF and flush immediately."""
    _log(log_fh, "TX", cmd)
    conn.write((cmd + "\r\n").encode("utf-8"))
    conn.flush()   # Force OS to push bytes to the CH340 immediately


def _wait_for_ack(conn, log_fh, timeout=1.0):
    """
    Wait for 'K' ACK from uC.
    Lines starting with '#' are treated as debug output and are logged
    but do not satisfy the ACK condition.

    Returns:
        bool: True if 'K' received within timeout.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conn.in_waiting > 0:
            line = conn.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            _log(log_fh, "RX", line)
            if line.startswith("#"):
                continue          # debug comment from uC -- keep waiting
            if line == "K":
                return True
            # Unexpected response
            return False
        time.sleep(0.001)
    _log(log_fh, "RX", "TIMEOUT -- no ACK received")
    return False


def _wait_for_data(conn, log_fh, timeout=READ_TIMEOUT):
    """
    Wait for a 'D,<value>' response from uC.

    Returns:
        int or None: 12-bit ADC value if received, None on timeout/error.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conn.in_waiting > 0:
            line = conn.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            _log(log_fh, "RX", line)
            if line.startswith("#"):
                continue
            if line.startswith("D,"):
                try:
                    value = int(line.split(",")[1].strip())
                    return value
                except (IndexError, ValueError) as e:
                    _log(log_fh, "RX", f"Parse error: {e}")
                    return None
            # Any other line is unexpected
            _log(log_fh, "RX", f"Unexpected response (expected D,<value>): {line}")
            return None
        time.sleep(0.001)
    _log(log_fh, "RX", "TIMEOUT -- no D,<value> received within 5 s")
    return None


# ============================================================================
# CORE TASK
# ============================================================================

def read_sensor(conn, sensor_name, element_code, log_fh):
    """
    Execute the full read sequence for one sensor.

    Args:
        conn:         Open serial.Serial connection
        sensor_name:  Human-readable name (for logging)
        element_code: Integer element code (e.g. 0x2D)
        log_fh:       Open log file handle

    Returns:
        int or None: 12-bit reading, or None on failure.
    """
    elem_cmd = f"O,A,{element_code:02X}"   # hex -- uC parses with strtoul base 16

    log_fh.write(f"\n--- Reading sensor: {sensor_name} "
                 f"(element code {element_code:#04x}) ---\n")
    log_fh.flush()
    print(f"\n  [Sensor: {sensor_name}]")

    # Step 1 -- Select element, then wait 100 ms for mux/signal to settle
    _send_command(conn, elem_cmd, log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(ELEM_SELECT_DELAY)          # 100 ms settle

    # Step 2 -- ADC trigger 1 (7C), then 10 ms gap before trigger 2
    _send_command(conn, ADC_CMD_1, log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(ADC_INTER_DELAY)            # 10 ms between the two ADC commands

    # Step 3 -- ADC trigger 2 (3C), then 100 ms for uC to complete ADC conversion
    # Both Python and uC are now synchronised: uC starts conversion on 3C,
    # Python waits 100 ms before polling, so D,<value> should already be waiting.
    _send_command(conn, ADC_CMD_2, log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(ADC_SETTLE_DELAY)           # 100 ms -- uC finishes ADC, sends D,<value>

    # Step 4 -- Read data (should arrive quickly after the 100 ms settle above)
    value = _wait_for_data(conn, log_fh)

    if value is not None:
        print(f"  OK {sensor_name} = {value}")
    else:
        print(f"  FAIL {sensor_name} -- no data received")

    return value


def run_env_read(conn):
    """
    Read all three environmental sensors and append results to CSV.

    Args:
        conn: Open serial.Serial connection from task1_usb_init.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("\n" + "=" * 60)
    print("TASK 2 -- ENV READ")
    print("=" * 60)

    results = {}

    with open(LOG_FILE, "a", buffering=1, encoding="utf-8") as log_fh:
        log_fh.write(f"\n{'='*60}\n")
        log_fh.write(f"ENV READ RUN -- {timestamp}\n")
        log_fh.write(f"{'='*60}\n")

        for sensor_name, element_code in SENSORS:
            value = read_sensor(conn, sensor_name, element_code, log_fh)
            results[sensor_name] = value if value is not None else ""

        log_fh.write(f"\nResults: {results}\n")

    # Append to CSV (create with header if file doesn't exist)
    file_exists = os.path.isfile(CSV_FILE)
    with open(CSV_FILE, "a", newline="") as csv_fh:
        writer = csv.DictWriter(csv_fh, fieldnames=CSV_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": timestamp,
            "VAC_IP":    results.get("VAC_IP",   ""),
            "TEMP_IP":   results.get("TEMP_IP",  ""),
            "MAINS_V":   results.get("MAINS_V",  ""),
        })

    print(f"\n  Results appended to {CSV_FILE}")
    print(f"  Log written to      {LOG_FILE}")
    print("=" * 60)

    return results


# ============================================================================
# ENTRY POINT (standalone test -- requires live hardware)
# ============================================================================

if __name__ == "__main__":
    from task1_usb_init import init_uart

    conn = init_uart()
    try:
        run_env_read(conn)
    finally:
        conn.close()
        print("Connection closed.")
