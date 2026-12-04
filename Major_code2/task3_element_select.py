"""
Task 3 - Element Select
========================
Iterates over all 45 sensor elements (ele1 ... ele45).
For each element:
  1. Send  O,A,<element_index>   where index runs 0x00 (ele1) ... 0x2C (ele45)
  2. Wait  100 ms                (allow hardware to settle after element select)
  3. Send  O,A,<att_command>     where att_command = att_value + 0x40
                                  (maps 0-63  ->  0x40-0x7F)
  4. Wait for ACK ('K') after each command before continuing.

att values are loaded from json2_new.json.
All commands and responses are logged to element_select.log.

Command mapping examples:
  att_value = 0   ->  O,A,40
  att_value = 45  ->  O,A,6D
  att_value = 63  ->  O,A,7F
"""

import json
import time
from datetime import datetime

# ============================================================================
# CONSTANTS
# ============================================================================
JSON2_PATH       = "json2_new.json"
LOG_FILE         = "element_select.log"

INTER_CMD_DELAY  = 0.100   # 100 ms between element select and att command
ACK_TIMEOUT      = 1.0     # seconds to wait for 'K' after each command

ATT_OFFSET       = 0x40    # att_value 0 -> 0x40, att_value 63 -> 0x7F
TOTAL_ELEMENTS   = 45      # ele1 ... ele45 -> indices 0x00 ... 0x2C


# ============================================================================
# JSON LOADING
# ============================================================================

def load_att_values(json2_path=JSON2_PATH):
    """
    Load attenuator values from json2_new.json.

    Returns:
        list of int: att_values indexed 0-44 (ele1=index 0, ele45=index 44).

    Raises:
        FileNotFoundError: If json2_new.json is missing.
        ValueError:        If att_value is out of 0-63 range.
    """
    with open(json2_path, "r") as f:
        data = json.load(f)

    table = data.get("table", [])
    if len(table) != TOTAL_ELEMENTS:
        raise ValueError(
            f"Expected {TOTAL_ELEMENTS} elements in json2, found {len(table)}."
        )

    att_values = []
    for entry in table:
        val = int(entry["att_value"])
        if not (0 <= val <= 63):
            raise ValueError(
                f"att_value {val} for {entry['element']} is out of range 0-63."
            )
        att_values.append(val)

    return att_values


# ============================================================================
# LOGGING
# ============================================================================

def _log(log_fh, direction, message):
    """Write a timestamped entry to the log file and print to console."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    arrow = ">>" if direction == "TX" else ("<<" if direction == "RX" else "--")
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


def _wait_for_ack(conn, log_fh, timeout=ACK_TIMEOUT):
    """
    Block until the uC sends 'K' or timeout expires.
    Lines starting with '#' are logged as debug output and ignored for ACK.

    Returns:
        bool: True if ACK received, False on timeout.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conn.in_waiting > 0:
            line = conn.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            _log(log_fh, "RX", line)
            if line.startswith("#"):
                continue          # debug/comment from uC -- keep waiting
            if line == "K":
                return True
            # Any other response is unexpected
            _log(log_fh, "--", f"WARNING: Expected 'K', got '{line}'")
            return False
        time.sleep(0.001)

    _log(log_fh, "--", "WARNING: Timeout -- no ACK received")
    return False


# ============================================================================
# CORE TASK
# ============================================================================

def run_element_select(conn, json2_path=JSON2_PATH):
    """
    Run the element selection loop for all 45 sensors.

    For each element (index 0 ... 44 = 0x00 ... 0x2C):
      - Send element select command:  O,A,<index_hex>
      - Wait 100 ms (for hardware mux to settle)
      - Send attenuator command:      O,A,<att_value + 0x40 as hex>
      - Wait for ACK after each

    Args:
        conn:       Open serial.Serial connection from task1_usb_init.
        json2_path: Path to json2_new.json (override for testing).
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print("\n" + "=" * 60)
    print("TASK 3 -- ELEMENT SELECT")
    print("=" * 60)

    # Load attenuator values
    print(f"  Loading attenuator values from {json2_path}...")
    att_values = load_att_values(json2_path)
    print(f"  OK Loaded {len(att_values)} elements.\n")

    success_count = 0
    fail_count    = 0

    with open(LOG_FILE, "a", buffering=1, encoding="utf-8") as log_fh:
        log_fh.write(f"\n{'='*60}\n")
        log_fh.write(f"ELEMENT SELECT RUN -- {timestamp}\n")
        log_fh.write(f"{'='*60}\n")

        for idx in range(TOTAL_ELEMENTS):
            element_name   = f"ele{idx + 1}"
            element_index  = idx               # 0x00 ... 0x2C
            att_val        = att_values[idx]
            att_cmd_byte   = att_val + ATT_OFFSET   # maps to 0x40...0x7F

            elem_cmd = f"O,A,{element_index:02X}"    # hex -- uC parses with strtoul base 16
            att_cmd  = f"O,A,{att_cmd_byte:02X}"     # hex

            log_fh.write(
                f"\n[{element_name}] index={element_index} "
                f"att={att_val} -> cmd={att_cmd_byte}\n"
            )
            print(f"\n  [{element_name}] "
                  f"index={element_index}  "
                  f"att_val={att_val}  "
                  f"att_cmd={att_cmd_byte}")

            # --- Send element select ---
            _send_command(conn, elem_cmd, log_fh)
            ack1 = _wait_for_ack(conn, log_fh)

            # 100 ms gap -- allow hardware mux to settle
            time.sleep(INTER_CMD_DELAY)

            # --- Send attenuator command ---
            _send_command(conn, att_cmd, log_fh)
            ack2 = _wait_for_ack(conn, log_fh)

            if ack1 and ack2:
                success_count += 1
                _log(log_fh, "--", f"{element_name} OK complete")
            else:
                fail_count += 1
                _log(log_fh, "--",
                     f"{element_name} FAIL ACK missing "
                     f"(elem_ack={ack1}, att_ack={ack2})")

    # Summary
    print(f"\n{'=' * 60}")
    print(f"  Element select complete.")
    print(f"  OK Success: {success_count}  FAIL Failed: {fail_count}")
    print(f"  Log written to {LOG_FILE}")
    print("=" * 60)

    return success_count, fail_count


# ============================================================================
# ENTRY POINT (standalone test -- requires live hardware)
# ============================================================================

if __name__ == "__main__":
    from task1_usb_init import init_uart

    conn = init_uart()
    try:
        run_element_select(conn)
    finally:
        conn.close()
        print("Connection closed.")
