/*
  arduino_vi.ino - Example firmware for VIP Profiler.
  Works on Arduino (AVR) and STM32 (STM32duino core).

  Sends one line per sample:   V:18.734,I:0.5123
  VIP Profiler reads the names V and I, sets the units to V and A,
  and calculates the power (W) on the PC.

  Voltage: resistor divider to A0  (see the comment below)
  Current: shunt resistor + amplifier (e.g. INA181) to A1, or any current sensor
           with an analog output. For an I2C sensor (INA219 / INA226) replace
           readCurrent() with the library call.

  Commands from the PC (Advanced configuration -> Send to device):
      RATE 10      -> 10 samples per second
*/

const int   PIN_V = A0;
const int   PIN_I = A1;

// Voltage divider: V_panel = V_pin * (R1 + R2) / R2
const float R1 = 100000.0;      // measured value of the top resistor
const float R2 = 10000.0;       // measured value of the bottom resistor

// Current sensor: I = (V_pin - I_ZERO_V) / I_V_PER_A
const float I_ZERO_V  = 0.0;    // sensor output at 0 A
const float I_V_PER_A = 1.0;    // sensor output in volt per ampere (shunt x gain)

#if defined(ARDUINO_ARCH_STM32)
const float VREF = 3.3;
const int   ADC_BITS = 12;
#else
const float VREF = 5.0;         // measure the real 5 V for best accuracy
const int   ADC_BITS = 10;
#endif

const float ADC_MAX = (float)((1UL << ADC_BITS) - 1);
unsigned long periodMs = 100;   // 10 samples per second
const int OVERSAMPLE = 32;

float readPin(int pin) {
  unsigned long sum = 0;
  for (int i = 0; i < OVERSAMPLE; i++) sum += analogRead(pin);
  return (float)sum / OVERSAMPLE * VREF / ADC_MAX;
}

float readVoltage() { return readPin(PIN_V) * (R1 + R2) / R2; }
float readCurrent() { return (readPin(PIN_I) - I_ZERO_V) / I_V_PER_A; }

void handleCommand() {
  static char buf[32];
  static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      buf[n] = 0;
      if (n > 5 && strncmp(buf, "RATE ", 5) == 0) {
        float r = atof(buf + 5);
        if (r > 0 && r <= 1000) periodMs = (unsigned long)(1000.0 / r);
        Serial.print("# rate set to ");
        Serial.println(1000.0 / periodMs);
      }
      n = 0;
    } else if (n < sizeof(buf) - 1) {
      buf[n++] = c;
    }
  }
}

void setup() {
  Serial.begin(115200);
#if defined(ARDUINO_ARCH_STM32)
  analogReadResolution(ADC_BITS);
#endif
  Serial.println("# VIP Profiler example started");
}

void loop() {
  static unsigned long next = millis();
  handleCommand();
  if ((long)(millis() - next) < 0) return;
  next += periodMs;
  Serial.print("V:");
  Serial.print(readVoltage(), 3);
  Serial.print(",I:");
  Serial.println(readCurrent(), 4);
}
