#pragma once

#include "config.h"

class Servos {
public:
    virtual ~Servos() = default;

    /** Bring up the servos; false if they are not reachable. */
    virtual bool begin() = 0;

    /** Read closure (0 open, 1 closed) and measured torque in Nm per channel. */
    virtual void read(float closure[NUM_CHANNELS], float torque[NUM_CHANNELS]) = 0;

    /** Command a resisting torque in Nm per channel plus a bias in Nm per channel (tension and compensation, toward open when positive, at any closure); enable false drops the resisting torque. */
    virtual void write(const float torque[NUM_CHANNELS], bool enable, const float bias[NUM_CHANNELS]) = 0;

    /** Servo shaft velocity in rad/s per channel, positive when closing. */
    virtual void velocity(float out[NUM_CHANNELS]) const = 0;

    /** Store the current positions as closure 0. */
    virtual void capture_open() {}

    /** True for the stand-in without hardware. */
    virtual bool is_stub() const { return false; }

    /** True while a servo is lost or reports a hardware error; torque must stay off. */
    virtual bool fault() const { return false; }
};
