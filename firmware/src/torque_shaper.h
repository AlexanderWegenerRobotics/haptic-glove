#pragma once

#include "config.h"

class TorqueShaper {
public:
    /** Host torque to servo torque: contact damping, slew limit, clamp and soft start; zero when disabled. */
    void update(const float closure[NUM_CHANNELS], const float target[NUM_CHANNELS], float damping, float slew,
                bool enable, float dt, float out[NUM_CHANNELS]);

private:
    float previous_[NUM_CHANNELS] = {};
    float velocity_[NUM_CHANNELS] = {};
    float output_[NUM_CHANNELS] = {};
    float ramp_ = 0.0f;
    bool primed_ = false;
};
