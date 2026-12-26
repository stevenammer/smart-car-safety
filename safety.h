#pragma once
#include <stdint.h>

struct Drive {
  int direction = 0;
  uint32_t received = 0;

  void command(int value, uint32_t now) {
    direction = (value >= 1 && value <= 4) ? value : 0;
    received = now;
  }

  int poll(uint32_t now, bool connected) {
    // Unsigned subtraction also works across millis() rollover.
    if (!connected || uint32_t(now - received) >= 500u) direction = 0;
    return direction;
  }
};

inline int motorPower(int speed, int offset) {
  if (speed <= 0) return 0;
  const int power = speed + offset; // speed 0..160, offset -32..32
  return power < 0 ? 0 : (power > 160 ? 160 : power);
}
