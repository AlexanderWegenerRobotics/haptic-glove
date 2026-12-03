#include "glove_mode.h"

void GloveMode::begin() {
    stable_ = raw_last_ = digitalRead(KILL_PIN) == (KILL_SWITCH_NC ? HIGH : LOW);
}

bool GloveMode::pressed() {
    bool raw = digitalRead(KILL_PIN) == (KILL_SWITCH_NC ? HIGH : LOW);
    uint32_t ms = millis();
    if (raw != raw_last_) {
        raw_last_ = raw;
        change_ms_ = ms;
    }
    if (raw == stable_ || ms - change_ms_ < BUTTON_DEBOUNCE_MS) return false;
    stable_ = raw;
    return stable_;
}

bool GloveMode::update(const float closure[NUM_CHANNELS], bool stub, bool fault, float dt) {
    if (pressed()) {
        if (state_ == GloveState::Off) {
            state_ = GloveState::Calibrate;
            calibrated_ = false;
            still_s_ = 0.0f;
            memcpy(reference_, closure, sizeof(reference_));
        } else if (state_ == GloveState::Calibrate && calibrated_) {
            state_ = GloveState::Active;
        } else if (state_ == GloveState::Active) {
            state_ = GloveState::Off;
        }
    }

    float target = state_ == GloveState::Calibrate ? CALIB_TENSION_NM : state_ == GloveState::Active ? TENDON_TENSION_NM : 0.0f;
    if (state_ == GloveState::Off) {
        tension_ = 0.0f;
    } else {
        float step = max(CALIB_TENSION_NM, TENDON_TENSION_NM) / ENABLE_RAMP_S * dt;
        tension_ += constrain(target - tension_, -step, step);
    }

    comp_gain_ = (state_ == GloveState::Active && !fault) ? min(comp_gain_ + dt / ENABLE_RAMP_S, 1.0f) : 0.0f;

    if (state_ != GloveState::Calibrate || calibrated_) return false;
    bool moved = false;
    for (int i = 0; i < NUM_CHANNELS; i++) {
        if (fabsf(closure[i] - reference_[i]) > CALIB_STILL_CLOSURE) moved = true;
    }
    if (moved || fault) {
        memcpy(reference_, closure, sizeof(reference_));
        still_s_ = 0.0f;
        return false;
    }
    if (fabsf(tension_ - CALIB_TENSION_NM) > 1e-6f) return false;
    still_s_ += dt;
    if (!stub && still_s_ < CALIB_SETTLE_S) return false;
    calibrated_ = true;
    return true;
}
