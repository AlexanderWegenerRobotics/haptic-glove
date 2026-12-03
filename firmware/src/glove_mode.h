#pragma once

#include "config.h"

enum class GloveState : uint8_t { Off, Calibrate, Active };

class GloveMode {
public:
    /** Take the current button level as released so a button held at boot does not switch on. */
    void begin();

    /** Debounce the button, step off -> calibrate -> active -> off, settle the calibration and ramp the tension; returns true once when the zero point is to be captured. */
    bool update(const float closure[NUM_CHANNELS], bool stub, bool fault, float dt);

    /** Current state. */
    GloveState state() const { return state_; }

    /** True once the calibration zero point is stored, so the next press engages. */
    bool calibrated() const { return calibrated_; }

    /** Tendon tension to apply now in Nm. */
    float tension() const { return tension_; }

    /** Weight 0 to 1 for the friction compensation, ramped in while active. */
    float comp_gain() const { return comp_gain_; }

private:
    /** True once per debounced press. */
    bool pressed();

    GloveState state_ = GloveState::Off;
    bool stable_ = false;
    bool raw_last_ = false;
    uint32_t change_ms_ = 0;
    bool calibrated_ = false;
    float still_s_ = 0.0f;
    float reference_[NUM_CHANNELS] = {};
    float tension_ = 0.0f;
    float comp_gain_ = 0.0f;
};
