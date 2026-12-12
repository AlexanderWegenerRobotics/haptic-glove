#include "imu.h"

#include <Wire.h>

constexpr uint8_t LSM_ADDRS[2] = {0x6A, 0x6B};
constexpr uint8_t LSM_WHO_AM_I = 0x0F;
constexpr uint8_t LSM_CTRL1_XL = 0x10;
constexpr uint8_t LSM_CTRL2_G = 0x11;
constexpr uint8_t LSM_CTRL3_C = 0x12;
constexpr uint8_t LSM_OUTX_L_G = 0x22;
constexpr uint8_t ACCEL_416HZ_2G = 0x60;
constexpr uint8_t GYRO_416HZ_2000DPS = 0x6C;
constexpr uint8_t BDU_AUTO_INCREMENT = 0x44;

void Imus::begin() {
    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN, IMU_I2C_HZ);
    Wire.setTimeOut(IMU_I2C_TIMEOUT_MS);
    for (int slot = 0; slot < IMU_SLOTS; slot++) {
        if (IMU_TCA_CHANNELS[slot] >= 0) init(slot);
    }
    last_retry_ms_ = millis();
}

bool Imus::update(ImuSample &sample) {
    uint32_t ms = millis();
    if (ms - last_retry_ms_ >= IMU_RETRY_MS) {
        last_retry_ms_ = ms;
        for (int k = 0; k < IMU_SLOTS; k++) {
            int slot = (retry_next_ + k) % IMU_SLOTS;
            if (IMU_TCA_CHANNELS[slot] < 0 || present_[slot]) continue;
            retry_next_ = slot + 1;
            init(slot);
            return false;
        }
    }
    for (int k = 0; k < IMU_SLOTS; k++) {
        int slot = (next_ + k) % IMU_SLOTS;
        if (!present_[slot]) continue;
        next_ = slot + 1;
        uint8_t b[12];
        sample.t_us = micros();
        if (!select(IMU_TCA_CHANNELS[slot]) || !read_regs(addr_[slot], LSM_OUTX_L_G, b, sizeof(b))) {
            if (++failures_[slot] >= IMU_LOST_READS) present_[slot] = false;
            return false;
        }
        failures_[slot] = 0;
        sample.index = slot;
        for (int i = 0; i < 3; i++) {
            sample.gyro[i] = int16_t(b[2 * i] | (b[2 * i + 1] << 8));
            sample.accel[i] = int16_t(b[6 + 2 * i] | (b[7 + 2 * i] << 8));
        }
        return true;
    }
    return false;
}

int Imus::count() const {
    int n = 0;
    for (int slot = 0; slot < IMU_SLOTS; slot++) n += present_[slot];
    return n;
}

bool Imus::init(int slot) {
    present_[slot] = false;
    failures_[slot] = 0;
    if (!select(IMU_TCA_CHANNELS[slot])) return false;
    for (uint8_t addr : LSM_ADDRS) {
        uint8_t who = 0;
        if (!read_regs(addr, LSM_WHO_AM_I, &who, 1) || (who != 0x69 && who != 0x6A)) continue;
        if (!write_reg(addr, LSM_CTRL3_C, BDU_AUTO_INCREMENT) || !write_reg(addr, LSM_CTRL1_XL, ACCEL_416HZ_2G) ||
            !write_reg(addr, LSM_CTRL2_G, GYRO_416HZ_2000DPS)) {
            return false;
        }
        addr_[slot] = addr;
        present_[slot] = true;
        return true;
    }
    return false;
}

bool Imus::select(int channel) {
    Wire.beginTransmission(IMU_TCA_ADDR);
    Wire.write(uint8_t(1 << channel));
    return Wire.endTransmission() == 0;
}

bool Imus::write_reg(uint8_t addr, uint8_t reg, uint8_t val) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    Wire.write(val);
    return Wire.endTransmission() == 0;
}

bool Imus::read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t n) {
    Wire.beginTransmission(addr);
    Wire.write(reg);
    if (Wire.endTransmission(false) != 0) return false;
    if (Wire.requestFrom(addr, uint8_t(n)) != n) return false;
    for (size_t i = 0; i < n; i++) buf[i] = Wire.read();
    return true;
}
