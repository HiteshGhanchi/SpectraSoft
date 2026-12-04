"""
Task 4 - Spectroscopy Sequence
================================
Runs the full acquisition sequence:

  Step 1 — RESET
    Send O,A,9C  → wait RESET_HOLD_TIME → Send O,A,C3
    Hold for RESET_HOLD_TIME seconds (configurable).

  Step 2 — AR FLUSH (Purge)
    Send O,A,CB  (Argon valve open)
    Wait purge duration from json1 (seq1 value = seconds for first row).
    Then run PRESPARK for each of the 3 sequences:
      - Send O,A,C9               (prespark enable)
      - Send O,B,<source_nibble + 0b100>  (7-bit: 4-bit source MSB | 100 LSB)
      - Wait preburn duration (ms) from json1
      - Send O,A,00               (prespark OFF = 0x00 = decimal 0 = binary 100 OFF)

  Step 3 — INTEGRATION (per sequence)
    Send O,A,8C  (integration trigger)
    Wait integ duration (ms) from json1
    For each element in the sequence (from json3_updated.json):
      - Send O,A,<element_hex>    (select element, hex index 0x00..0x2C)
      - Wait ELEM_SELECT_DELAY
      - Send O,A,7C               (ADC trigger 1)
      - Wait ADC_INTER_DELAY
      - Send O,A,3C               (ADC trigger 2)
      - Wait ADC_SETTLE_DELAY
      - Read D,<value>
      - Store result

  Step 4 — CLEAN
    Send O,A,9C
    Wait clean duration (ms) from json1 (value=0 → no wait, but command still sent)

All ADC results are written to sequence_data.csv with 3 columns (seq1, seq2, seq3).
Each row corresponds to an element index (ele1..ele45). Empty cell if element not
in that sequence.

All commands/responses are logged to spectro_sequence.log.
"""

import json
import time
import csv
import os
from datetime import datetime

# ============================================================================
# CONSTANTS — all timing values configurable here
# ============================================================================
JSON1_PATH          = "json1.json"
JSON3_PATH          = "json3_updated.json"
LOG_FILE            = "spectro_sequence.log"
CSV_FILE            = "sequence_data.csv"

# Step 1 — Reset
RESET_HOLD_TIME     = 0.5      # seconds — hold time between 9C and C3, and after C3

# Step 3 — ADC timing (same as task2)
ELEM_SELECT_DELAY   = 0.100    # 100 ms after element select (mux settle)
ADC_INTER_DELAY     = 0.010    # 10 ms between 7C and 3C ADC triggers
ADC_SETTLE_DELAY    = 0.100    # 100 ms after 3C (uC ADC conversion time)
READ_TIMEOUT        = 5.0      # Max seconds to wait for D,<value>

ACK_TIMEOUT         = 1.0      # Max seconds to wait for K ACK

TOTAL_ELEMENTS      = 45       # ele1 ... ele45 → hex index 0x00 ... 0x2C

# Source name → 4-bit nibble map (MSB, combined with 0b100 LSB to form 7-bit O,B byte)
# Example: "3 Peak Spark" → nibble=0b0001 → O,B byte = 0b0001_100 = 0x0C
# These are placeholders — update nibble values as required by hardware spec.
SOURCE_NIBBLE_MAP = {
    "3 Peak Spark":  0b0001,   # placeholder
    "Normal Spark":  0b0010,   # placeholder
    "Lamp":          0b0100,   # placeholder
    "Cleaning":      0b1000,   # placeholder
}


# ============================================================================
# JSON LOADING
# ============================================================================

def load_json1(path=JSON1_PATH):
    """
    Load json1 and extract timing parameters.

    Returns dict with keys:
      purge_s      : purge duration in seconds (seq1 value, first row = seconds)
      preburn_ms   : {1: int, 2: int, 3: int}  preburn per sequence in ms
      integ_ms     : {1: int, 2: int, 3: int}  integration per sequence in ms
      clean_ms     : int  clean duration in ms
      source_names : {1: str, 2: str, 3: str}  source name per sequence
    """
    with open(path, "r") as f:
        data = json.load(f)

    seq  = data["seq"]
    purge_s = float(seq["purge"]["seq1"])          # first row → seconds

    preburn_ms = {
        1: int(seq["preburn"]["seq1"]),
        2: int(seq["preburn"]["seq2"]),
        3: int(seq["preburn"]["seq3"]),
    }
    integ_ms = {
        1: int(seq["integ"]["seq1"]),
        2: int(seq["integ"]["seq2"]),
        3: int(seq["integ"]["seq3"]),
    }
    clean_ms  = int(data["seq"]["clean"]["value"])

    source_names = {
        1: seq["source"]["seq1"],
        2: seq["source"]["seq2"],
        3: seq["source"]["seq3"],
    }

    return {
        "purge_s":      purge_s,
        "preburn_ms":   preburn_ms,
        "integ_ms":     integ_ms,
        "clean_ms":     clean_ms,
        "source_names": source_names,
    }


def load_json3(path=JSON3_PATH):
    """
    Load json3_updated.json and return a dict mapping
    sequence number (1/2/3) → list of element names in that sequence.

    Element names are like 'ele1'..'ele45'; hex index = (N-1) = 0x00..0x2C.
    """
    with open(path, "r") as f:
        data = json.load(f)

    seq_elements = {1: [], 2: [], 3: []}
    for ch in data["channels"]:
        seq_num = int(ch["seq"])
        if seq_num in seq_elements:
            seq_elements[seq_num].append(ch["ele_name"])
    return seq_elements


# ============================================================================
# LOGGING
# ============================================================================

def _log(log_fh, direction, message):
    ts    = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    arrow = ">>" if direction == "TX" else ("<<" if direction == "RX" else "--")
    line  = f"[{ts}] {arrow} {message}"
    print(f"  {line}")
    log_fh.write(line + "\n")
    log_fh.flush()


# ============================================================================
# LOW-LEVEL HELPERS  (mirror of task2/task3 pattern)
# ============================================================================

def _send_command(conn, cmd, log_fh):
    _log(log_fh, "TX", cmd)
    conn.write((cmd + "\r\n").encode("utf-8"))
    conn.flush()


def _wait_for_ack(conn, log_fh, timeout=ACK_TIMEOUT):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conn.in_waiting > 0:
            line = conn.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            _log(log_fh, "RX", line)
            if line.startswith("#"):
                continue
            if line == "K":
                return True
            _log(log_fh, "--", f"WARNING: Expected 'K', got '{line}'")
            return False
        time.sleep(0.001)
    _log(log_fh, "--", "WARNING: Timeout — no ACK received")
    return False


def _wait_for_data(conn, log_fh, timeout=READ_TIMEOUT):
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
                    return int(line.split(",")[1].strip())
                except (IndexError, ValueError) as e:
                    _log(log_fh, "--", f"Parse error: {e}")
                    return None
            _log(log_fh, "--", f"Unexpected (expected D,<value>): {line}")
            return None
        time.sleep(0.001)
    _log(log_fh, "--", "TIMEOUT — no D,<value> received within timeout")
    return None


# ============================================================================
# STEP 1 — RESET
# ============================================================================

def _step_reset(conn, log_fh):
    print("\n" + "-" * 50)
    print("  STEP 1 — RESET")
    print("-" * 50)

    log_fh.write("\n--- STEP 1: RESET ---\n")

    _send_command(conn, "O,A,9C", log_fh)
    _wait_for_ack(conn, log_fh)

    print(f"  → Holding reset for {RESET_HOLD_TIME}s...")
    time.sleep(RESET_HOLD_TIME)

    _send_command(conn, "O,A,C3", log_fh)
    _wait_for_ack(conn, log_fh)

    time.sleep(RESET_HOLD_TIME)   # settle after C3
    print("  ✓ Reset complete.")


# ============================================================================
# STEP 2 — AR FLUSH + PRESPARK (per sequence)
# ============================================================================

def _step_ar_flush_and_prespark(conn, log_fh, params, seq_num):
    """
    Run Ar flush (purge) then prespark for the given sequence number.

    Args:
        params  : dict from load_json1()
        seq_num : 1, 2, or 3
    """
    purge_s      = params["purge_s"]
    preburn_ms   = params["preburn_ms"][seq_num]
    source_name  = params["source_names"][seq_num]

    print(f"\n  {'─'*45}")
    print(f"  STEP 2 — AR FLUSH + PRESPARK  (seq {seq_num}: {source_name})")
    print(f"  {'─'*45}")
    log_fh.write(f"\n--- STEP 2: AR FLUSH + PRESPARK (seq {seq_num}) ---\n")

    # Argon valve open
    print(f"  → Purge: O,A,CB  (Ar valve ON) — wait {purge_s}s...")
    _send_command(conn, "O,A,CB", log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(purge_s)

    # Prespark enable
    print(f"  → Prespark ON: O,A,C9")
    _send_command(conn, "O,A,C9", log_fh)
    _wait_for_ack(conn, log_fh)

    # Source select via Port B: 4-bit nibble << 3 | 0b100
    nibble = SOURCE_NIBBLE_MAP.get(source_name)
    if nibble is None:
        log_fh.write(f"  WARNING: Unknown source '{source_name}', defaulting nibble=0\n")
        nibble = 0b0000
    ob_byte = (nibble << 3) | 0b100     # 4-bit MSB | 100 = 7-bit value
    print(f"  → Source '{source_name}': nibble={bin(nibble)} → O,B,{ob_byte:02X}")
    _send_command(conn, f"O,B,{ob_byte:02X}", log_fh)
    _wait_for_ack(conn, log_fh)

    # Wait preburn duration
    print(f"  → Preburn delay: {preburn_ms} ms...")
    time.sleep(preburn_ms / 1000.0)

    # Prespark OFF
    print(f"  → Prespark OFF: O,A,00")
    _send_command(conn, "O,A,00", log_fh)
    _wait_for_ack(conn, log_fh)

    print(f"  ✓ Ar flush + prespark seq {seq_num} complete.")


# ============================================================================
# STEP 3 — INTEGRATION + ELEMENT ADC READS (per sequence)
# ============================================================================

def _step_integration(conn, log_fh, params, seq_num, seq_elements):
    """
    Run integration and ADC read loop for all elements in the given sequence.

    Args:
        params       : dict from load_json1()
        seq_num      : 1, 2, or 3
        seq_elements : list of element name strings for this sequence (e.g. ['ele3','ele7'])

    Returns:
        dict: { element_name: adc_value_or_None }
    """
    integ_ms = params["integ_ms"][seq_num]

    print(f"\n  {'─'*45}")
    print(f"  STEP 3 — INTEGRATION  (seq {seq_num}, {len(seq_elements)} elements)")
    print(f"  {'─'*45}")
    log_fh.write(f"\n--- STEP 3: INTEGRATION (seq {seq_num}) ---\n")

    # Integration trigger
    print(f"  → Integration trigger: O,A,8C — wait {integ_ms} ms...")
    _send_command(conn, "O,A,8C", log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(integ_ms / 1000.0)

    results = {}

    for ele_name in seq_elements:
        # Derive element index from name: ele1→0, ele2→1, ..., ele45→44
        try:
            ele_idx = int(ele_name.lower().replace("ele", "")) - 1
        except ValueError:
            log_fh.write(f"  WARNING: Cannot parse element name '{ele_name}', skipping.\n")
            continue

        elem_hex = f"{ele_idx:02X}"
        print(f"\n  [{ele_name}] index=0x{elem_hex}", end="", flush=True)
        log_fh.write(f"\n  [{ele_name}] index=0x{elem_hex}\n")

        # Select element
        _send_command(conn, f"O,A,{elem_hex}", log_fh)
        _wait_for_ack(conn, log_fh)
        time.sleep(ELEM_SELECT_DELAY)

        # ADC trigger 1
        _send_command(conn, "O,A,7C", log_fh)
        _wait_for_ack(conn, log_fh)
        time.sleep(ADC_INTER_DELAY)

        # ADC trigger 2
        _send_command(conn, "O,A,3C", log_fh)
        _wait_for_ack(conn, log_fh)
        time.sleep(ADC_SETTLE_DELAY)

        # Read data
        value = _wait_for_data(conn, log_fh)
        if value is not None:
            print(f"  → {value}")
            results[ele_name] = value
        else:
            print(f"  → FAIL")
            results[ele_name] = None

    print(f"\n  ✓ Integration seq {seq_num} complete. ({len(results)} reads)")
    return results


# ============================================================================
# STEP 4 — CLEAN
# ============================================================================

def _step_clean(conn, log_fh, clean_ms):
    print(f"\n  {'─'*45}")
    print(f"  STEP 4 — CLEAN  ({clean_ms} ms)")
    print(f"  {'─'*45}")
    log_fh.write(f"\n--- STEP 4: CLEAN ---\n")

    _send_command(conn, "O,A,9C", log_fh)
    _wait_for_ack(conn, log_fh)
    time.sleep(clean_ms / 1000.0)
    print("  ✓ Clean complete.")


# ============================================================================
# CSV OUTPUT
# ============================================================================

def _write_csv(all_results):
    """
    Write sequence_data.csv with columns: element, seq1, seq2, seq3.
    Rows are ele1..ele45. Empty cell if element not in that sequence.

    Args:
        all_results: { seq_num: { ele_name: value_or_None } }
    """
    headers = ["element", "seq1", "seq2", "seq3"]

    with open(CSV_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for i in range(1, TOTAL_ELEMENTS + 1):
            ele_name = f"ele{i}"
            row = {"element": ele_name}
            for seq_num in (1, 2, 3):
                seq_data = all_results.get(seq_num, {})
                val = seq_data.get(ele_name)
                row[f"seq{seq_num}"] = val if val is not None else ""
            writer.writerow(row)

    print(f"\n  ✓ Results written to {CSV_FILE}")


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def run_spectro_sequence(conn):
    """
    Run the full spectroscopy acquisition sequence (Task 4).

    Args:
        conn: Open serial.Serial connection from task1_usb_init.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print("\n" + "=" * 60)
    print("TASK 4 — SPECTROSCOPY SEQUENCE")
    print("=" * 60)
    time.sleep(0.3)

    # Load configuration
    print("  → Loading json1 (timing/sequence params)...")
    params = load_json1(JSON1_PATH)
    print(f"  ✓ Purge={params['purge_s']}s | "
          f"Preburn={params['preburn_ms']} ms | "
          f"Integ={params['integ_ms']} ms | "
          f"Clean={params['clean_ms']} ms")

    print("  → Loading json3_updated (element-sequence map)...")
    seq_elements = load_json3(JSON3_PATH)
    for s, elems in seq_elements.items():
        print(f"     Seq {s}: {elems}")
    time.sleep(0.3)

    all_results = {}   # { seq_num: { ele_name: value } }

    with open(LOG_FILE, "a", buffering=1, encoding="utf-8") as log_fh:
        log_fh.write(f"\n{'='*60}\n")
        log_fh.write(f"SPECTRO SEQUENCE RUN — {timestamp}\n")
        log_fh.write(f"{'='*60}\n")

        # ── Step 1: Reset ────────────────────────────────────────────────────
        _step_reset(conn, log_fh)
        time.sleep(0.3)

        # ── Steps 2 & 3: Loop over sequences 1, 2, 3 ────────────────────────
        for seq_num in (1, 2, 3):
            print(f"\n{'#'*60}")
            print(f"#  SEQUENCE {seq_num} / 3")
            print(f"{'#'*60}")

            _step_ar_flush_and_prespark(conn, log_fh, params, seq_num)
            time.sleep(0.2)

            results = _step_integration(
                conn, log_fh, params, seq_num, seq_elements[seq_num]
            )
            all_results[seq_num] = results
            time.sleep(0.2)

        # ── Step 4: Clean ────────────────────────────────────────────────────
        _step_clean(conn, log_fh, params["clean_ms"])
        time.sleep(0.2)

        log_fh.write(f"\nAll results: {all_results}\n")

    # Write CSV
    _write_csv(all_results)

    print(f"\n  ✓ Log written to {LOG_FILE}")
    print("\n" + "=" * 60)
    print("  TASK 4 COMPLETE")
    print("=" * 60 + "\n")
    time.sleep(0.5)

    return all_results


# ============================================================================
# ENTRY POINT (standalone test — requires live hardware)
# ============================================================================

if __name__ == "__main__":
    from task1_usb_init import init_uart

    conn = init_uart()
    try:
        run_spectro_sequence(conn)
    finally:
        conn.close()
        print("Connection closed.")
