#pragma once

#include <Arduino.h>

constexpr int NUM_CHANNELS = 3;

constexpr int RGB_LED_PIN = 48;
constexpr uint8_t RGB_LED_LEVEL = 20;
constexpr int KILL_PIN = 7;
constexpr bool KILL_SWITCH_NC = false;  // false: normally open, pressed pulls the pin to GND | true: normally closed, pressed opens it
constexpr uint32_t BUTTON_DEBOUNCE_MS = 30;
constexpr uint32_t LED_SLOW_BLINK_MS = 1000;
constexpr uint32_t LED_FAST_BLINK_MS = 200;
constexpr uint32_t LED_HEARTBEAT_MS = 2000;
constexpr uint32_t LED_HEARTBEAT_ON_MS = 100;

constexpr int I2C_SDA_PIN = 14;
constexpr int I2C_SCL_PIN = 13;

constexpr int IMU_SLOTS = 4;
constexpr int8_t IMU_TCA_CHANNELS[IMU_SLOTS] = {0, 1, -1, -1};  // TCA9548A channel per IMU, order palm, thumb, index, middle | -1: not used
constexpr uint8_t IMU_TCA_ADDR = 0x70;
constexpr uint32_t IMU_I2C_HZ = 400000;
constexpr uint16_t IMU_I2C_TIMEOUT_MS = 2;
constexpr uint8_t IMU_EVERY_N_CYCLES = 1;  // 1: one IMU read per state period, IMUs take turns | 2: one read every second period
constexpr uint16_t IMU_LOST_READS = 25;
constexpr uint32_t IMU_RETRY_MS = 1000;

constexpr uint32_t UART_BAUD = 921600;
constexpr uint32_t STATE_PERIOD_US = 2000;
constexpr uint32_t FEEDBACK_TIMEOUT_US = 50000;

constexpr float TORQUE_LIMIT = 0.2f;
constexpr float DAMPING_LIMIT = 0.05f;
constexpr float VELOCITY_FILTER_HZ = 30.0f;
constexpr float ENABLE_RAMP_S = 0.8f;

constexpr bool USE_STUB = false;  // false: XL330 servos, stub if they do not answer | true: always stub

constexpr int SERVO_TX_PIN = 5;
constexpr int SERVO_RX_PIN = 6;
constexpr uint32_t SERVO_BAUD = 1000000;
constexpr uint32_t SERVO_REPLY_TIMEOUT_US = 1000;
constexpr uint32_t SERVO_RETRY_MS = 1000;
constexpr uint16_t SERVO_LOST_CYCLES = 25;
constexpr uint8_t SERVO_IDS[NUM_CHANNELS] = {1, 2, 3};  // thumb, index, middle
constexpr int8_t SERVO_CLOSE_DIR[NUM_CHANNELS] = {-1, 1, 1};  // +1 | -1: position direction that closes the finger
constexpr bool SERVO_OPEN_AT_BOOT = true;  // true: position at boot is open | false: SERVO_OPEN_DEG is open
constexpr float SERVO_OPEN_DEG[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f};
constexpr float SERVO_RANGE_DEG[NUM_CHANNELS] = {90.0f, 90.0f, 90.0f};
constexpr float SERVO_TORQUE_NM_PER_A = 0.15f;
constexpr int16_t SERVO_CURRENT_LIMIT_MA = 500;
constexpr uint8_t SERVO_WATCHDOG_X20MS = 5;
constexpr float CLOSURE_FADE_IN = 0.05f;
constexpr float TENDON_TENSION_NM = 0.005f;  // Nm toward open while active, keeps the tendons taut | 0: off
constexpr float CALIB_TENSION_NM = 0.007f;
constexpr float CALIB_SETTLE_S = 0.5f;
constexpr float CALIB_STILL_CLOSURE = 0.01f;
constexpr float FRICTION_COULOMB_NM = 0.003f;  // Nm of gear friction cancelled in the direction of motion while active | 0: off
constexpr float FRICTION_VISCOUS_NMS = 0.0f;  // Nm s/rad of speed-proportional friction cancelled while active | 0: off
constexpr float FRICTION_SMOOTH_RAD_S = 1.0f;
constexpr float FRICTION_VELOCITY_HZ = 20.0f;
constexpr float FRICTION_COMP_LIMIT_NM = 0.01f;
constexpr float BIAS_LIMIT_NM = 0.03f;
constexpr float TEMP_FADE_START_C = 55.0f;
constexpr float TEMP_FADE_END_C = 65.0f;
constexpr uint32_t SLOW_POLL_PERIOD_MS = 300;

constexpr float STUB_PERIOD_S = 3.0f;
constexpr float STUB_STIFFNESS = 0.5f;
constexpr float STUB_NATURAL_HZ = 5.0f;
constexpr float STUB_DAMPING_RATIO = 0.7f;
