#include <Arduino.h>
#include <Wire.h>
#include <stdarg.h>

#include "dxl_bus.h"

constexpr int SDA_PIN = 14;
constexpr int SCL_PIN = 13;
constexpr int KILL_PIN = 7;
constexpr int RGB_PIN = 48;
constexpr uint8_t RGB_LEVEL = 20;
constexpr uint32_t I2C_HZ = 400000;
constexpr uint8_t TCA_ADDR = 0x70;
constexpr uint8_t LSM_WHO_AM_I = 0x0F;
constexpr uint8_t LSM_CTRL1_XL = 0x10;
constexpr uint8_t LSM_CTRL2_G = 0x11;
constexpr uint8_t LSM_CTRL3_C = 0x12;
constexpr uint8_t LSM_OUTX_L_G = 0x22;
constexpr float ACC_G_PER_LSB = 0.061e-3f;
constexpr float GYRO_DPS_PER_LSB = 70e-3f;
constexpr uint32_t PRINT_PERIOD_MS = 100;
constexpr int SERVO_TX_PIN = 5;
constexpr int SERVO_RX_PIN = 6;
constexpr uint32_t SERVO_SCAN_BAUDS[] = {1000000, 57600};
constexpr uint32_t SERVO_SCAN_TIMEOUT_US = 5000;
constexpr uint8_t SERVO_MAX_ID = 252;
constexpr uint16_t XL330_M077_MODEL = 1190;
constexpr uint32_t DEBOUNCE_MS = 20;

constexpr int WATCH_PINS[] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 18, 21, 38, 39, 40, 41, 42, 45, 46, 47};
constexpr int NUM_WATCH_PINS = sizeof(WATCH_PINS) / sizeof(WATCH_PINS[0]);

struct Imu {
    int channel;
    uint8_t addr;
    uint8_t who;
};

Imu imus[16];
int num_imus = 0;
bool tca_ok = false;
bool streaming = true;
int stream_index = 0;
uint32_t last_print_ms = 0;
bool kill_state = false;
bool kill_raw_last = false;
uint32_t kill_change_ms = 0;
constexpr int PROBE_PIN = 4;
bool probing = false;
int probe_last = -1;
DxlBus dxl;
bool watching = false;
bool watch_level[NUM_WATCH_PINS];

/** Print formatted text to both USB ports so either cable works. */
void out(const char *fmt, ...) {
    char buf[256];
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(buf, sizeof(buf), fmt, args);
    va_end(args);
    n = min(n, int(sizeof(buf)) - 1);
    if (n <= 0) return;
    if (Serial.availableForWrite() >= n) Serial.write(buf, n);
    Serial0.write(buf, n);
}

/** True if a device acknowledges its address. */
bool ping(uint8_t addr) {
    Wire.beginTransmission(addr);
    return Wire.endTransmission() == 0;
}

/** Write the TCA9548A channel mask. */
bool tca_write(uint8_t mask) {
    Wire.beginTransmission(TCA_ADDR);
    Wire.write(mask);
    return Wire.endTransmission() == 0;
}

/** Read the TCA9548A channel mask back, -1 on failure. */
int tca_read() {
    if (Wire.requestFrom(TCA_ADDR, uint8_t(1)) != 1) return -1;
    return Wire.read();
}

/** Write one register of an I2C device. */
bool write_reg(uint8_t addr, uint8_t reg, uint8_t val) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    Wire.write(val);
    return Wire.endTransmission() == 0;
}

/** Read n consecutive registers of an I2C device. */
bool read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t n) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(addr, uint8_t(n)) != n) return false;
    for (size_t i = 0; i < n; i++) buf[i] = Wire.read();
    return true;
}

/** Name the chip behind an LSM6DS3-family WHO_AM_I value. */
const char *imu_name(uint8_t who) {
    if (who == 0x69) return "LSM6DS3";
    if (who == 0x6A) return "LSM6DS3TR-C / LSM6DSL";
    if (who == 0x6C) return "LSM6DSO";
    return "unknown";
}

/** Set the IMU to 104 Hz, +-2 g and +-2000 dps with block data update. */
bool imu_configure(const Imu &imu) {
    if (!tca_write(1 << imu.channel)) return false;
    return write_reg(imu.addr, LSM_CTRL3_C, 0x44) && write_reg(imu.addr, LSM_CTRL1_XL, 0x40) &&
           write_reg(imu.addr, LSM_CTRL2_G, 0x4C);
}

/** Scan the main bus, check the TCA9548A, then scan each of its channels for IMUs. */
void scan() {
    num_imus = 0;
    stream_index = 0;
    bool on_main[128] = {false};

    out("\n=== I2C scan (SDA %d, SCL %d) ===\n", SDA_PIN, SCL_PIN);
    tca_write(0);
    int found = 0;
    for (uint8_t a = 0x08; a < 0x78; a++) {
        if (!ping(a)) continue;
        on_main[a] = true;
        found++;
        out("main bus: 0x%02X%s\n", a, a == TCA_ADDR ? "  <- TCA9548A" : "");
    }
    if (found == 0) out("main bus: nothing answers. Check 3V3/GND to the TCA, and that SDA/SCL are not swapped.\n");

    tca_ok = on_main[TCA_ADDR];
    if (!tca_ok) {
        out("TCA9548A: NOT found at 0x70. Check A0-A2 are open and RST is not pulled low.\n");
        return;
    }
    bool mask_ok = tca_write(0xA5) && tca_read() == 0xA5 && tca_write(0x00) && tca_read() == 0x00;
    out("TCA9548A: found, channel register read-back %s\n", mask_ok ? "OK" : "FAILED");

    for (int ch = 0; ch < 8; ch++) {
        if (!tca_write(1 << ch)) {
            out("ch%d: could not select\n", ch);
            continue;
        }
        int n = 0;
        for (uint8_t a = 0x08; a < 0x78; a++) {
            if (on_main[a] || !ping(a)) continue;
            n++;
            uint8_t who = 0;
            bool is_imu = (a == 0x6A || a == 0x6B) && read_regs(a, LSM_WHO_AM_I, &who, 1);
            if (is_imu) {
                out("ch%d: 0x%02X  WHO_AM_I 0x%02X (%s)\n", ch, a, who, imu_name(who));
                if (num_imus < 16) imus[num_imus++] = {ch, a, who};
            } else {
                out("ch%d: 0x%02X  (not an IMU address)\n", ch, a);
            }
        }
        if (n == 0) out("ch%d: -\n", ch);
    }
    tca_write(0);

    for (int i = 0; i < num_imus; i++) {
        bool ok = imu_configure(imus[i]);
        out("configure IMU ch%d 0x%02X: %s\n", imus[i].channel, imus[i].addr, ok ? "OK" : "FAILED");
    }
    out("=== %d IMU(s). Keys: s rescan, n next IMU, p pause/resume stream, g pin finder, b servo bus check, v GND/3V3 probe on GPIO 4, d data line check on GPIO 4, m servo scan ===\n\n", num_imus);
}

/** Read and print one sample of the current IMU. */
void stream_imu() {
    const Imu &imu = imus[stream_index];
    uint8_t b[12];
    if (!tca_write(1 << imu.channel) || !read_regs(imu.addr, LSM_OUTX_L_G, b, 12)) {
        out("ch%d 0x%02X: read failed\n", imu.channel, imu.addr);
        return;
    }
    float v[6];
    for (int i = 0; i < 6; i++) v[i] = int16_t(b[2 * i] | (b[2 * i + 1] << 8));
    float gx = v[0] * GYRO_DPS_PER_LSB, gy = v[1] * GYRO_DPS_PER_LSB, gz = v[2] * GYRO_DPS_PER_LSB;
    float ax = v[3] * ACC_G_PER_LSB, ay = v[4] * ACC_G_PER_LSB, az = v[5] * ACC_G_PER_LSB;
    float norm = sqrtf(ax * ax + ay * ay + az * az);
    out("ch%d  acc %+5.2f %+5.2f %+5.2f g  |a| %4.2f   gyro %+7.1f %+7.1f %+7.1f dps\n", imu.channel, ax, ay, az, norm,
        gx, gy, gz);
}

/** Put all free GPIOs on pull-ups and list the ones already pulled low. */
void watch_start() {
    out("\n=== pin finder: press the button, every GPIO that changes is printed. g to stop ===\n");
    for (int i = 0; i < NUM_WATCH_PINS; i++) pinMode(WATCH_PINS[i], INPUT_PULLUP);
    delay(5);
    for (int i = 0; i < NUM_WATCH_PINS; i++) {
        watch_level[i] = digitalRead(WATCH_PINS[i]);
        if (!watch_level[i]) out("GPIO %d is LOW already (tied to GND?)\n", WATCH_PINS[i]);
    }
    watching = true;
}

/** Print every watched GPIO whose level changed. */
void watch_update() {
    for (int i = 0; i < NUM_WATCH_PINS; i++) {
        bool level = digitalRead(WATCH_PINS[i]);
        if (level == watch_level[i]) continue;
        watch_level[i] = level;
        out("GPIO %d: %s\n", WATCH_PINS[i], level ? "HIGH" : "LOW");
    }
}

/** Release the watched GPIOs and restore the kill button input. */
void watch_stop() {
    for (int i = 0; i < NUM_WATCH_PINS; i++) pinMode(WATCH_PINS[i], INPUT);
    pinMode(KILL_PIN, INPUT_PULLUP);
    watching = false;
    out("=== pin finder stopped ===\n");
}

/** Drive the servo DATA line on GPIO 6 low and list the GPIOs that follow it, which finds the 1 kOhm TX pin. */
void bus_check() {
    const int data_pin = 6;
    out("\n=== servo bus check: GPIO %d driven LOW ===\n", data_pin);
    for (int i = 0; i < NUM_WATCH_PINS; i++) {
        if (WATCH_PINS[i] != data_pin) pinMode(WATCH_PINS[i], INPUT_PULLUP);
    }
    pinMode(data_pin, OUTPUT);
    digitalWrite(data_pin, HIGH);
    delay(5);
    bool high_before[NUM_WATCH_PINS];
    for (int i = 0; i < NUM_WATCH_PINS; i++) high_before[i] = digitalRead(WATCH_PINS[i]);
    digitalWrite(data_pin, LOW);
    delay(5);
    int found = 0;
    for (int i = 0; i < NUM_WATCH_PINS; i++) {
        if (WATCH_PINS[i] == data_pin) continue;
        if (high_before[i] && !digitalRead(WATCH_PINS[i])) {
            out("GPIO %d follows the DATA line\n", WATCH_PINS[i]);
            found++;
        }
    }
    if (found == 0) out("no GPIO follows GPIO %d: the 1 kOhm is not connected to GPIO %d's net\n", data_pin, data_pin);
    for (int i = 0; i < NUM_WATCH_PINS; i++) pinMode(WATCH_PINS[i], INPUT);
    pinMode(KILL_PIN, INPUT_PULLUP);
    out("=== done ===\n");
}

/** Classify what the probe pin touches: 0 GND, 1 3V3, 2 open or signal. */
int probe_read() {
    pinMode(PROBE_PIN, INPUT_PULLUP);
    delay(2);
    bool up = digitalRead(PROBE_PIN);
    pinMode(PROBE_PIN, INPUT_PULLDOWN);
    delay(2);
    bool down = digitalRead(PROBE_PIN);
    if (!up) return 0;
    if (down) return 1;
    return 2;
}

/** Print the probe result whenever it changes. */
void probe_update() {
    static const char *names[] = {"GND", "3V3", "open (not connected or a signal line)"};
    int r = probe_read();
    if (r == probe_last) return;
    probe_last = r;
    out("GPIO %d probe: %s\n", PROBE_PIN, names[r]);
}

/** Start or stop the GND/3V3 probe on PROBE_PIN. */
void probe_toggle() {
    probing = !probing;
    probe_last = -1;
    if (probing) {
        out("\n=== probe: jumper from GPIO %d to the pin you want to test. v to stop ===\n", PROBE_PIN);
    } else {
        pinMode(PROBE_PIN, INPUT);
        out("=== probe stopped ===\n");
    }
}

/** Find which TCA channel line the probe pin touches by pulling the main SDA or SCL low with each channel selected. */
void data_check() {
    out("\n=== data line check: jumper from GPIO %d to the header pin ===\n", PROBE_PIN);
    const int lines[2] = {SDA_PIN, SCL_PIN};
    const char *names[2] = {"SD", "SC"};
    int found = 0;
    for (int ch = 0; ch < 8; ch++) {
        for (int l = 0; l < 2; l++) {
            Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);
            tca_write(1 << ch);
            Wire.end();
            pinMode(PROBE_PIN, INPUT_PULLUP);
            pinMode(lines[l], OUTPUT);
            digitalWrite(lines[l], HIGH);
            delay(2);
            bool high_before = digitalRead(PROBE_PIN);
            digitalWrite(lines[l], LOW);
            delay(2);
            bool low_after = !digitalRead(PROBE_PIN);
            digitalWrite(lines[l], HIGH);
            pinMode(lines[l], INPUT_PULLUP);
            if (high_before && low_after) {
                out("probe is on %s%d (%s, channel %d)\n", names[l], ch, l == 0 ? "SDA" : "SCL", ch);
                found++;
            }
        }
    }
    if (found == 0) out("probe follows no channel line: not a data pin, or GND/3V3\n");
    pinMode(PROBE_PIN, INPUT);
    Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);
    Wire.setTimeOut(20);
    tca_write(0);
    out("=== done ===\n");
}

/** Print model, firmware, settings and live state of one servo that answered. */
void servo_info(uint8_t id, uint32_t baud) {
    uint32_t model = 0, fw = 0, baud_idx = 0, ret_delay = 0, volt = 0, temp = 0, pos = 0, hw_err = 0, torque = 0;
    dxl.read(id, 0, 2, model);
    dxl.read(id, 6, 1, fw);
    dxl.read(id, 8, 1, baud_idx);
    dxl.read(id, 9, 1, ret_delay);
    dxl.read(id, 64, 1, torque);
    dxl.read(id, 70, 1, hw_err);
    dxl.read(id, 132, 4, pos);
    dxl.read(id, 144, 2, volt);
    dxl.read(id, 146, 1, temp);
    out("servo ID %u @ %lu bps: model %lu%s, fw %lu, return delay %lu us, torque %s\n", id, (unsigned long)baud,
        (unsigned long)model, model == XL330_M077_MODEL ? " (XL330-M077)" : "", (unsigned long)fw,
        (unsigned long)(ret_delay * 2), torque ? "ON" : "off");
    out("    supply %.1f V, %lu C, position %ld (%.1f deg), hardware error 0x%02lX\n", volt * 0.1f, (unsigned long)temp,
        (long)int32_t(pos), int32_t(pos) * 0.088f, (unsigned long)hw_err);
}

/** Send test bytes on the half-duplex line and check that they come back on RX, which proves GPIO 5 -> 1 kOhm -> DATA -> GPIO 6. */
void echo_test() {
    const uint8_t pattern[8] = {0x55, 0xAA, 0x00, 0xFF, 0x12, 0x34, 0x56, 0x78};
    Serial1.begin(1000000, SERIAL_8N1, SERVO_RX_PIN, SERVO_TX_PIN);
    delay(2);
    while (Serial1.available()) Serial1.read();
    Serial1.write(pattern, sizeof(pattern));
    Serial1.flush();
    delay(2);
    uint8_t got[16];
    size_t n = 0;
    while (Serial1.available() && n < sizeof(got)) got[n++] = Serial1.read();
    bool match = n == sizeof(pattern) && memcmp(got, pattern, sizeof(pattern)) == 0;
    out("echo test: sent %u bytes, got %u back, %s\n", unsigned(sizeof(pattern)), unsigned(n),
        match ? "OK (ESP side of the bus works)" : "FAILED (check GPIO 5 -> 1 kOhm -> DATA -> GPIO 6)");
    if (n > 0 && !match) {
        out("    received:");
        for (size_t i = 0; i < n; i++) out(" %02X", got[i]);
        out("\n");
    }
}

/** Ping every ID at 1 Mbps and 57600 bps and list the servos that answer. */
void servo_scan() {
    out("\n=== servo scan (TX GPIO %d via 1 kOhm, RX GPIO %d) ===\n", SERVO_TX_PIN, SERVO_RX_PIN);
    echo_test();
    int found = 0;
    for (uint32_t baud : SERVO_SCAN_BAUDS) {
        dxl.begin(Serial1, SERVO_RX_PIN, SERVO_TX_PIN, baud, SERVO_SCAN_TIMEOUT_US);
        out("%lu bps ...\n", (unsigned long)baud);
        for (int id = 0; id <= SERVO_MAX_ID; id++) {
            if (!dxl.ping(id)) continue;
            servo_info(id, baud);
            found++;
        }
    }
    if (found == 0) out("no servo answers: DC supply on? DATA on GPIO 6, GND shared? servo LED blinked at power-up?\n");
    out("=== %d servo(s) ===\n", found);
}

/** Handle a single-key command. */
void handle_key(int c) {
    if (c == 's') scan();
    if (c == 'n' && num_imus > 0) {
        stream_index = (stream_index + 1) % num_imus;
        out("streaming IMU on ch%d\n", imus[stream_index].channel);
    }
    if (c == 'p') streaming = !streaming;
    if (c == 'b') bus_check();
    if (c == 'v') probe_toggle();
    if (c == 'd') data_check();
    if (c == 'm') servo_scan();
    if (c == 'g') watching ? watch_stop() : watch_start();
}

/** Debounce the kill button and report every change. */
void update_button() {
    bool raw = digitalRead(KILL_PIN) == LOW;
    uint32_t now = millis();
    if (raw != kill_raw_last) {
        kill_raw_last = raw;
        kill_change_ms = now;
    }
    if (raw != kill_state && now - kill_change_ms >= DEBOUNCE_MS) {
        kill_state = raw;
        out("button: %s\n", kill_state ? "PRESSED" : "released");
    }
}

/** Red while the button is pressed, green with IMUs found, blue with only the TCA, white blink otherwise. */
void update_led() {
    if (kill_state) neopixelWrite(RGB_PIN, RGB_LEVEL, 0, 0);
    else if (num_imus > 0) neopixelWrite(RGB_PIN, 0, RGB_LEVEL, 0);
    else if (tca_ok) neopixelWrite(RGB_PIN, 0, 0, RGB_LEVEL);
    else if (millis() % 1000 < 500) neopixelWrite(RGB_PIN, RGB_LEVEL, RGB_LEVEL, RGB_LEVEL);
    else neopixelWrite(RGB_PIN, 0, 0, 0);
}

void setup() {
    pinMode(KILL_PIN, INPUT_PULLUP);
    Serial.setTxTimeoutMs(0);
    Serial.begin(115200);
    Serial0.begin(115200);
    delay(1500);
    out("\nhaptic glove board check\nbutton on GPIO %d: %s at boot\n", KILL_PIN,
        digitalRead(KILL_PIN) == LOW ? "PRESSED (check for a short to GND)" : "released");
    kill_state = kill_raw_last = digitalRead(KILL_PIN) == LOW;
    Wire.begin(SDA_PIN, SCL_PIN, I2C_HZ);
    Wire.setTimeOut(20);
    scan();
}

void loop() {
    while (Serial.available()) handle_key(Serial.read());
    while (Serial0.available()) handle_key(Serial0.read());
    if (probing) {
        probe_update();
        delay(50);
        return;
    }
    if (watching) {
        watch_update();
        delay(5);
        return;
    }
    update_button();
    update_led();
    uint32_t now = millis();
    if (streaming && num_imus > 0 && now - last_print_ms >= PRINT_PERIOD_MS) {
        last_print_ms = now;
        stream_imu();
    }
}
