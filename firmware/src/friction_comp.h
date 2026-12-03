#pragma once

#include "config.h"

class FrictionComp {
public:
    /** Torque per channel in Nm (positive toward open) that cancels gear friction in the direction of motion, scaled by gain 0 to 1. */
    void update(const float velocity[NUM_CHANNELS], float gain, float dt, float out[NUM_CHANNELS]);

private:
    float filtered_[NUM_CHANNELS] = {};
};
