#include "friction_comp.h"

void FrictionComp::update(const float velocity[NUM_CHANNELS], float gain, float dt, float out[NUM_CHANNELS]) {
    float alpha = expf(-TWO_PI * FRICTION_VELOCITY_HZ * dt);
    for (int i = 0; i < NUM_CHANNELS; i++) {
        float v = isfinite(velocity[i]) ? velocity[i] : 0.0f;
        filtered_[i] = alpha * filtered_[i] + (1.0f - alpha) * v;
        float w = filtered_[i];
        float assist = FRICTION_COULOMB_NM * tanhf(w / FRICTION_SMOOTH_RAD_S) + FRICTION_VISCOUS_NMS * w;
        out[i] = -constrain(gain, 0.0f, 1.0f) * constrain(assist, -FRICTION_COMP_LIMIT_NM, FRICTION_COMP_LIMIT_NM);
    }
}
