/*
 * TEST FIRMWARE - ADC value = physical channel * CHANNEL_STEP
 * ===========================================================
 * Same protocol as atmega2560pro_virtual_ports.ino (including H,<0|1> for -HV),
 * but the I command does not read the 12 input pins. It answers with a number
 * that tells you WHICH physical channel is selected:
 *
 *      D,<value>      value = channel * 80       (channel 1..48)
 *
 *      channel = value / 80            intensity shown by the app = value / 4095
 *      e.g. channel 1 = 80, channel 10 = 800, channel 45 = 3600, channel 48 = 3840
 *
 * The channel is the one chosen by the last element-select command
 * O,A,<channel-1> with the code 0x00..0x2F from BINARY CODE_rev2.pdf
 * (channel 1 = 00 ... channel 42 = 29, 43 = 2A, 46 VAC = 2D, 47 TEMP = 2E,
 * 48 MAINS = 2F). Before any select it answers 0.
 *
 * Every element select and every ATT command is also printed as a "#" line
 * (the app ignores these; watch them in the Arduino serial monitor):
 *      # SEL ch=17 code=10
 *      # ATT ch=17 value=5 code=45
 * so you can compare what the app sent with what you expected. Set DEBUG_LOG
 * to 0 to switch them off.
 *
 * Use it to check, on every page and job, that each row reads and writes the
 * right channel. Do not leave this on a real instrument.
 *
 * Spectroscopy Controller
 * =======================
 * Target : ATmega 2560 Pro
 * Baud   : 9600
 *
 * Command protocol (received from Python):
 *   O,<port>,<value>\n   — set output port  (port = A or B, value = hexadecimal)
 *   I\n                  — read 12-bit ADC value from INPUT_PINS
 *   T,<ms>\n             — non-blocking delay of <ms> milliseconds
 *   H,<0|1>\n            — -HV (NEG HV ON) off / on; other control bits kept
 *
 * Response protocol (sent back to Python):
 *   K\n                  — ACK: command was accepted / GPIO was set
 *                          Sent immediately after O and T commands.
 *   D,<value>\n          — ADC result: response to I command (also acts as ACK)
 *   # <text>\n           — debug / info message (Python ignores these)
 *
 * IMPORTANT — flow control:
 *   Python waits for K (or D,…) before sending the next command.
 *   The uC must therefore NEVER stop draining the serial RX buffer,
 *   including while a T delay is in progress.  The loop() function
 *   reads serial bytes unconditionally at the top, then decides
 *   whether to execute the buffered command based on the delay state.
 */

// value = channel * CHANNEL_STEP. 48 * 80 = 3840, inside the 12-bit range (4095).
#define CHANNEL_STEP 80
#define CHANNEL_COUNT 48     // BINARY CODE_rev2.pdf: ELE1 .. ELE48
#define DEBUG_LOG 1          // 1 = print "# SEL" / "# ATT" lines, 0 = silent

uint8_t selectedChannel = 0;               // 1..48, 0 = nothing selected yet
uint8_t attOfChannel[CHANNEL_COUNT + 1];   // last ATT sent for each channel

// ============================================================================
// PIN DEFINITIONS
// ============================================================================

// Port A — 8 digital output bits (D0..D7 of the logical "PortA")
const uint8_t PORTA_PINS[8] = {22, 23, 24, 25, 26, 27, 28, 29};

// Port B — 7 digital output bits (only 7 LSBs used, MSB ignored)
const uint8_t PORTB_PINS[7] = {32, 33, 34, 35, 36, 37, 38};

// Pulse pin — toggled briefly every time PortA value changes
const uint8_t PULSE_PIN = 30;

// ADC input pins — 12 bits read as individual digital lines
const uint8_t INPUT_PINS[12] = {54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65};

// Port A control group (BINARY CODE_rev2.pdf, "SET SIGNAL MEASUREMENT CONTROL").
// A Port A byte of the form 0b11xxxxxx selects the control group; each low bit
// is one function and they OR together (C3 = -HV + lamp, CB = -HV + lamp + argon).
const uint8_t CTRL_GROUP    = 0xC0;   // control group prefix (D7 = D6 = 1)
const uint8_t CTRL_GROUP_MASK = 0xC0;
const uint8_t CTRL_NEG_HV_ON = 0x01;  // C1  NEG HV ON
const uint8_t CTRL_FL_LAMP   = 0x02;  // C2  FL LAMP

// Built-in LED — heartbeat toggle on every processed command
const uint8_t DEBUG_LED = 13;

// ============================================================================
// STATE VARIABLES
// ============================================================================

String       inputString    = "";      // Accumulates incoming serial chars
bool         commandReady   = false;   // True when a complete line is buffered
unsigned long delayEndTime  = 0;       // millis() target for non-blocking delay
bool         inDelay        = false;   // True while a T command is running
uint8_t      lastPortAValue = 0;       // Used to detect PortA changes for pulse

// ============================================================================
// SETUP
// ============================================================================

void setup() {
  Serial.begin(9600);
  inputString.reserve(128);   // Generous buffer — longest command is ~12 chars

  pinMode(DEBUG_LED, OUTPUT);
  digitalWrite(DEBUG_LED, LOW);

  pinMode(PULSE_PIN, OUTPUT);
  digitalWrite(PULSE_PIN, LOW);

  for (int i = 0; i < 8; i++) {
    pinMode(PORTA_PINS[i], OUTPUT);
    digitalWrite(PORTA_PINS[i], LOW);
  }
  for (int i = 0; i < 7; i++) {
    pinMode(PORTB_PINS[i], OUTPUT);
    digitalWrite(PORTB_PINS[i], LOW);
  }
  for (int i = 0; i < 12; i++) {
    pinMode(INPUT_PINS[i], INPUT);
  }
  writePortB(0);
  Serial.println("# Spectroscopy Controller Ready (TEST: value = channel*80).");
}

// ============================================================================
// MAIN LOOP
// ============================================================================

void loop() {

  // --------------------------------------------------------------------------
  // 1. ALWAYS drain the hardware serial RX buffer.
  //    This runs unconditionally — even while a T delay is active —
  //    so incoming bytes never overflow the 64-byte hardware FIFO.
  //    Characters are appended to inputString until '\n' is received.
  // --------------------------------------------------------------------------
  while (Serial.available()) {
    char c = (char)Serial.read();

    if (c == '\n' || c == '\r') {
      if (inputString.length() > 0) {
        commandReady = true;
      }
    } else {
      // Guard against overrun (shouldn't happen with reserve(128),
      // but be defensive).
      if (inputString.length() < 127) {
        inputString += c;
      }
    }
  }

  // --------------------------------------------------------------------------
  // 2. Check whether an active delay has expired.
  // --------------------------------------------------------------------------
  if (inDelay) {
    if (millis() >= delayEndTime) {
      inDelay = false;
      // Delay just finished — fall through and process any buffered command.
    } else {
      // Still waiting.  Do NOT execute commands yet, but continue the loop
      // so serial bytes keep being read (handled above).
      return;
    }
  }

  // --------------------------------------------------------------------------
  // 3. Process one buffered command per loop iteration.
  //    (commandReady is only acted on when NOT in a delay.)
  // --------------------------------------------------------------------------
  if (commandReady) {
    digitalWrite(DEBUG_LED, !digitalRead(DEBUG_LED));   // Heartbeat
    processCommand(inputString);
    inputString    = "";
    commandReady   = false;
  }
}

// ============================================================================
// COMMAND PROCESSOR
// ============================================================================

void processCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  char type = toupper(cmd.charAt(0));

  // --------------------------------------------------------------------------
  // O,<port>,<value>  —  Set output port and ACK
  // --------------------------------------------------------------------------
  if (type == 'O') {
    int firstComma  = cmd.indexOf(',');
    int secondComma = cmd.indexOf(',', firstComma + 1);

    if (firstComma == -1 || secondComma == -1) {
      Serial.println("# ERROR: Malformed O command");
      return;
    }

    char    port = toupper(cmd.charAt(firstComma + 1));
    String  valueText = cmd.substring(secondComma + 1);
    char*   endPtr = nullptr;
    unsigned long parsedValue = strtoul(valueText.c_str(), &endPtr, 16);

    if (*valueText.c_str() == '\0' || *endPtr != '\0' || parsedValue > 0xFF) {
      Serial.println("# ERROR: Invalid hexadecimal output value");
      return;
    }

    uint8_t val = (uint8_t)parsedValue;

    if (port == 'A') {
      if (val < CHANNEL_COUNT) {
        selectedChannel = val + 1;                       // element select: channel - 1
#if DEBUG_LOG
        Serial.print("# SEL ch=");
        Serial.print(selectedChannel);
        Serial.print(" code=");
        Serial.println(val, HEX);
#endif
      } else if (val >= 0x40 && val <= 0x7F) {
        if (selectedChannel >= 1) {
          attOfChannel[selectedChannel] = val - 0x40;    // ATT for the selected channel
        }
#if DEBUG_LOG
        Serial.print("# ATT ch=");
        Serial.print(selectedChannel);
        Serial.print(" value=");
        Serial.print(val - 0x40);
        Serial.print(" code=");
        Serial.println(val, HEX);
#endif
      }
      writePortA(val);
    } else if (port == 'B') {
      writePortB(val);
    } else {
      Serial.println("# ERROR: Unknown port");
      return;
    }

    Serial.println("K");   // ACK — GPIO is now set
  }

  // --------------------------------------------------------------------------
  // I  —  Return channel*CHANNEL_STEP of the selected channel as D,<value> (test firmware)
  // --------------------------------------------------------------------------
  else if (type == 'I') {
    uint16_t result = (uint16_t)selectedChannel * CHANNEL_STEP;
    Serial.print("D,");
    Serial.println(result);   // D,<value> is the implicit ACK for I commands
  }

  // --------------------------------------------------------------------------
  // T,<ms>  —  Start non-blocking delay and ACK immediately
  //
  // The ACK is sent BEFORE the delay starts so Python can begin its own
  // matching sleep at the same moment, keeping both clocks in sync.
  // --------------------------------------------------------------------------
  else if (type == 'T') {
    int comma = cmd.indexOf(',');

    if (comma == -1) {
      Serial.println("# ERROR: Malformed T command");
      return;
    }

    unsigned long ms = (unsigned long)cmd.substring(comma + 1).toInt();

    delayEndTime = millis() + ms;
    inDelay      = true;
    Serial.println("K");        // ACK first — Python starts its sleep now
    // loop() will return early on the next iterations until millis() >= delayEndTime
  }

  // --------------------------------------------------------------------------
  // H,<0|1>  —  -HV (NEG HV ON, code C1) off / on, then ACK
  //
  // Only the NEG HV ON bit changes. If Port A already holds a control-group
  // byte (0b11xxxxxx) its other bits (lamp, ADC strobe, argon valve) are kept;
  // otherwise it starts from the lamp-on control byte, so ON = C3 and OFF = C2,
  // the same bytes the host already uses for reset and standby.
  // --------------------------------------------------------------------------
  else if (type == 'H') {
    int comma = cmd.indexOf(',');
    String state = (comma == -1) ? String("") : cmd.substring(comma + 1);
    state.trim();

    if (state != "0" && state != "1") {
      Serial.println("# ERROR: H command needs 0 (off) or 1 (on)");
      return;
    }

    uint8_t control = ((lastPortAValue & CTRL_GROUP_MASK) == CTRL_GROUP)
                          ? lastPortAValue
                          : (uint8_t)(CTRL_GROUP | CTRL_FL_LAMP);

    if (state == "1") {
      control |= CTRL_NEG_HV_ON;
    } else {
      control &= (uint8_t)~CTRL_NEG_HV_ON;
    }

    writePortA(control);
    Serial.println("K");
  }

  // --------------------------------------------------------------------------
  // Unknown command
  // --------------------------------------------------------------------------
  else {
    Serial.print("# ERROR: Unknown command: ");
    Serial.println(cmd);
  }
}

// ============================================================================
// GPIO HELPERS
// ============================================================================

/*
 * writePortA — write all 8 bits to PORTA_PINS.
 * Generates a short pulse on PULSE_PIN whenever the value changes.
 */
void writePortA(uint8_t val) {
  for (int i = 0; i < 8; i++) {
    digitalWrite(PORTA_PINS[i], (val >> i) & 0x01);
  }

  // Pulse only on value change to avoid spurious triggers
  if (val != lastPortAValue) {
    digitalWrite(PULSE_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(PULSE_PIN, LOW);
    lastPortAValue = val;
  }
}

/*
 * writePortB — write 7 LSBs to PORTB_PINS (MSB is ignored by hardware).
 */
void writePortB(uint8_t val) {
  val = val & 0x7F;   // Mask to 7 bits
  for (int i = 0; i < 7; i++) {
    digitalWrite(PORTB_PINS[i], (val >> i) & 0x01);
  }
}
