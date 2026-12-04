"""
Task 1 - USB Init
==================
Autodetects CH340 USB-UART adapter, opens serial connection,
and keeps it alive for subsequent tasks.
DTR and RTS are held LOW to prevent microcontroller reset on connect.
Falls back to COM3 if no CH340 is found via VID/PID scan.
"""

import serial
import serial.tools.list_ports
import time

# ============================================================================
# CONSTANTS
# ============================================================================
CH340_VID    = 0x1A86    # CH340 Vendor ID
CH340_PID    = 0x7523    # CH340 Product ID
DEFAULT_PORT = "COM3"    # Fallback if autodetect fails

BAUD_RATE  = 115200
BYTE_SIZE  = serial.EIGHTBITS
PARITY     = serial.PARITY_NONE
STOP_BITS  = serial.STOPBITS_ONE
READ_TIMEOUT = 2.0       # seconds


# ============================================================================
# DETECTION
# ============================================================================

def find_ch340_port():
    """
    Scan all available COM ports and return the port name of the first
    CH340 adapter found (matched by VID/PID).

    Returns:
        str: Port name (e.g. "COM4") if found, None otherwise.
    """
    print("Scanning COM ports for CH340 adapter...")
    ports = serial.tools.list_ports.comports()

    if not ports:
        print("  No COM ports detected on this machine.")
        return None

    for port in ports:
        vid = port.vid
        pid = port.pid
        print(f"  Found: {port.device} -- {port.description} "
              f"(VID={hex(vid) if vid else 'N/A'}, PID={hex(pid) if pid else 'N/A'})")

        if vid == CH340_VID and pid == CH340_PID:
            print(f"  OK CH340 matched on {port.device}")
            return port.device

    print("  No CH340 adapter found by VID/PID.")
    return None


# ============================================================================
# CONNECTION
# ============================================================================

def init_uart():
    """
    Initialise and return an open serial.Serial connection.

    Detection order:
      1. Scan all ports for CH340 VID/PID match.
      2. Fall back to DEFAULT_PORT (COM3) if nothing is found.

    DTR and RTS are explicitly set to False AFTER opening to prevent
    the CH340 from toggling the uC reset line.

    Returns:
        serial.Serial: Open serial connection ready for use.

    Raises:
        serial.SerialException: If the port cannot be opened.
    """
    port = find_ch340_port()

    if port is None:
        print(f"  Falling back to default port: {DEFAULT_PORT}")
        port = DEFAULT_PORT

    print(f"\nOpening {port} at {BAUD_RATE} baud...")

    # Open with dtr=False, rts=False to avoid toggling reset on connect
    conn = serial.Serial(
        port        = port,
        baudrate    = BAUD_RATE,
        bytesize    = BYTE_SIZE,
        parity      = PARITY,
        stopbits    = STOP_BITS,
        timeout     = READ_TIMEOUT,
        write_timeout = None,
        dsrdtr      = False,   # Do not drive DSR/DTR line
        rtscts      = False,   # No hardware flow control
    )

    # Belt-and-suspenders: explicitly lower both lines after open
    conn.dtr = False
    conn.rts = False

    # Give the CH340 and uC time to settle after port open
    time.sleep(0.5)

    # Drain startup messages (e.g. "# Spectroscopy Controller Ready.")
    # Read for up to 1 second, printing anything that arrives
    print("  Draining startup messages...")
    deadline = time.time() + 1.0
    while time.time() < deadline:
        if conn.in_waiting > 0:
            line = conn.readline().decode("utf-8", errors="replace").strip()
            if line:
                print(f"    uC startup: {line}")
        else:
            time.sleep(0.05)

    # Clear anything still in the buffer
    conn.reset_input_buffer()
    conn.reset_output_buffer()

    print(f"  Connected: {port} | {BAUD_RATE} baud | 8N1 | DTR=OFF | RTS=OFF")
    print(f"  Serial object: {conn}\n")

    return conn


# ============================================================================
# ENTRY POINT (standalone test)
# ============================================================================

if __name__ == "__main__":
    conn = init_uart()
    print("Connection is live. Press Ctrl+C to close.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        conn.close()
        print("Connection closed.")
