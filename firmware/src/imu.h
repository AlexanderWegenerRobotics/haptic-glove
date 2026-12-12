#pragma once

#include <Arduino.h>

#include "config.h"

struct ImuSample {
    uint8_t index;
    uint32_t t_us;
    int16_t gyro[3];
    int16_t accel[3];
};

class Imus {
public:
    /** Start I2C and set up every configured IMU that answers. */
    void begin();

    /** Read the next IMU in turn, or retry one missing IMU once per IMU_RETRY_MS; true when sample holds a new reading. */
    bool update(ImuSample &sample);

    /** Number of IMUs currently answering. */
    int count() const;

private:
    /** Find the IMU of one slot at either address behind its TCA channel and configure it. */
    bool init(int slot);

    /** Route the TCA9548A to one channel. */
    bool select(int channel);

    /** Write one register of an I2C device. */
    bool write_reg(uint8_t addr, uint8_t reg, uint8_t val);

    /** Read n consecutive registers of an I2C device. */
    bool read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t n);

    bool present_[IMU_SLOTS] = {};
    uint8_t addr_[IMU_SLOTS] = {};
    uint16_t failures_[IMU_SLOTS] = {};
    int next_ = 0;
    int retry_next_ = 0;
    uint32_t last_retry_ms_ = 0;
};
