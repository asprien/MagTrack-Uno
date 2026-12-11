/*
 * MagTrack Uno v1.0 - 4 x analog SS49E
 * Arduino Uno R3 (ATmega328P, 10-bit ADC, DEFAULT 5V reference)
 * S1=A0, S2=A1, S3=A2, S4=A3. SS49E power from Uno 5V/GND.
 * USB Serial CSV: milliseconds,S1,S2,S3,S4\n
 * No magnet detection or position calculation on the Arduino.
 * IMPORTANT: check exact sensor pinout using seller's datasheet BEFORE POWER.
 */

const uint8_t SENSOR_PINS[4] = {A0, A1, A2, A3};
const uint8_t SENSOR_COUNT = 4;
const uint8_t OVERSAMPLES = 8;
const unsigned long SAMPLE_INTERVAL_MS = 20UL; // 50 Hz nominal
unsigned long nextSampleAt = 0;

uint16_t readAveraged(uint8_t pin) {
  // Uno ADC multiplexer changes: discard first read after each channel change.
  (void)analogRead(pin);
  uint32_t total = 0;
  for (uint8_t i = 0; i < OVERSAMPLES; ++i) {
    total += (uint16_t)analogRead(pin);
  }
  return (uint16_t)((total + OVERSAMPLES / 2) / OVERSAMPLES);
}

void setup() {
  analogReference(DEFAULT);
  for (uint8_t i = 0; i < SENSOR_COUNT; ++i) {
    pinMode(SENSOR_PINS[i], INPUT);
  }
  Serial.begin(115200);
  Serial.println(F("#MAGTRACK_V1,ms,S1,S2,S3,S4"));
  nextSampleAt = millis();
}

void loop() {
  const unsigned long now = millis();
  // Signed subtraction makes comparisons safe across millis() wraparound.
  if ((long)(now - nextSampleAt) < 0) {
    return;
  }
  nextSampleAt += SAMPLE_INTERVAL_MS;
  if ((long)(now - nextSampleAt) >= 0) {
    nextSampleAt = now + SAMPLE_INTERVAL_MS;
  }

  uint16_t raw[4];
  for (uint8_t i = 0; i < SENSOR_COUNT; ++i) {
    raw[i] = readAveraged(SENSOR_PINS[i]);
  }

  Serial.print(now);
  for (uint8_t i = 0; i < SENSOR_COUNT; ++i) {
    Serial.print(',');
    Serial.print(raw[i]);
  }
  Serial.println();
}
