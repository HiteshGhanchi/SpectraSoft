"""Shared domain and hardware constants.

Keep configurable instrument limits here instead of repeating them in UI,
analysis, and hardware modules. UI styling dimensions and algorithm-local
values should remain close to the code that owns them.
"""

# ---------------------------------------------------------------------------
# Analytical-system capacities from the QC-E1 manual
# ---------------------------------------------------------------------------
ELEMENT_CHANNEL_COUNT = 45
ANALYTICAL_CHANNEL_COUNT = 32
SOURCE_CODE_COUNT = 16
SOURCE_CODE_MIN = 0x0
SOURCE_CODE_MAX = SOURCE_CODE_COUNT - 1
DEFAULT_SOURCE_CODE = 0x9  # Normal Spark = 0b1001
ANALYTICAL_CONDITION_GROUP_COUNT = 20
ANALYTICAL_GROUP_COUNT = 100
WORKING_CURVE_GROUP_COUNT = 5
STANDARD_GROUP_COUNT = 500
ANALYTICAL_SEQUENCE_COUNT = 3
MAX_ANALYSIS_BURNS = 3
MATRIX_CORRECTION_LIMIT = 8
REPRODUCIBILITY_MAX_MEASUREMENTS = 21

# ---------------------------------------------------------------------------
# Persisted field sizes
# ---------------------------------------------------------------------------
ANALYTICAL_GROUP_NAME_MAX_LENGTH = 100
SOURCE_CODE_NAME_MAX_LENGTH = 100
ELEMENT_NAME_MAX_LENGTH = 20
WAVELENGTH_MAX_LENGTH = 20

# ---------------------------------------------------------------------------
# Instrument value ranges
# ---------------------------------------------------------------------------
ATTENUATOR_MIN_VALUE = 0
ATTENUATOR_MAX_VALUE = 63
ATTENUATOR_COMMAND_OFFSET = 0x40
ADC_BIT_COUNT = 12
ADC_MAX_VALUE = (1 << ADC_BIT_COUNT) - 1
ADC_OVERFLOW_RATIO = 0.8
PERCENT_SCALE = 100.0
PURITY_TOTAL_PERCENT = 100.0

# ---------------------------------------------------------------------------
# ATT adjustment target (manual section 6; same for HPSG-300 and HVS)
# ---------------------------------------------------------------------------
ATT_ADJUSTMENT_TARGET_MIN = 0.5
ATT_ADJUSTMENT_TARGET_MAX = 0.6
# Manual section 6 step 9: the emission stops by itself when the display is
# full. The manual gives no count, so this is the app's choice.
ATT_ADJUSTMENT_MAX_READINGS = 60

# ---------------------------------------------------------------------------
# -HV (detector high voltage) on/off
# ---------------------------------------------------------------------------
# Full ATmega command lines, for example "O,B,xx". They are not known yet and
# will come with the MCU code. While they are None the -HV button is disabled
# and runs are not blocked (see core/hardware/high_voltage.py).
HIGH_VOLTAGE_ON_COMMAND = None
HIGH_VOLTAGE_OFF_COMMAND = None
# Manual 8.4 note 2: internal standard AR-No. 1 at 0.02 or less = measurement error.
INTERNAL_STANDARD_MIN_SIGNAL = 0.02

# ---------------------------------------------------------------------------
# ATmega/CH340 connection settings
# ---------------------------------------------------------------------------
UART_BAUD_RATE = 9600
CH340_VENDOR_ID = 0x1A86
CH340_PRODUCT_ID = 0x7523
DEFAULT_UART_PORT = "COM3"

# ---------------------------------------------------------------------------
# ATmega UART protocol timing
# ---------------------------------------------------------------------------
ELEMENT_SELECT_DELAY_SECONDS = 0.100
ADC_INTER_DELAY_SECONDS = 0.010
ADC_SETTLE_DELAY_SECONDS = 0.100
RESET_HOLD_SECONDS = 0.5
ATTENUATOR_ELEMENT_DELAY_SECONDS = 0.100

# Port B byte layout: bits 0-3 = source code (unshifted), bit 4 = STOP,
# bit 5 = START, bits 4+5 together = RESET. Bytes are sent as composed,
# never OR'd with previous Port B state.
PORT_B_STOP_BIT = 0x10
PORT_B_START_BIT = 0x20
PORT_B_RESET_BITS = 0x30
PORT_B_BIT_PULSE_MS = 1000
PORT_B_RESET_SETTLE_MS = 100
