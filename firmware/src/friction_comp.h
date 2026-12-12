#pragma once

#include "config.h"

class FrictionComp {
public:
    /** Torque in Nm per channel that cancels gear friction in the direction of motion, scaled by gain. */
    void update(const float velocity[NUM_CHANNELS], float gain, float dt, float out[NUM_CHANNELS]);

private:
    float filtered_[NUM_CHANNELS] = {};
};
