#pragma once
#include <stdint.h>

// Decides whether the wheels may turn. No Arduino code, so it can be tested on a computer.
struct Drive {
  int direction = 0;
  uint32_t received = 0;
  uint32_t session = 0;  // 0 = nobody holds the car, which is also the state after a restart
  uint32_t last = 0;     // highest command number seen in this session

  // Take control. Stops the car, and the newest claim wins. Pass a fresh random number.
  uint32_t claim(uint32_t random) {
    if (random == 0 || random == session) random = session + 1;
    session = random ? random : 1;
    last = 0;
    direction = 0;
    return session;
  }

  static bool newer(uint32_t a, uint32_t b) { return int32_t(a - b) > 0; }  // works across wraparound

  // False means refused: wrong session, or a command that is repeated or older than one already seen.
  bool move(uint32_t from, uint32_t number, int value, uint32_t now) {
    if (session == 0 || from != session || !newer(number, last) || value < 1 || value > 4) return false;
    last = number;
    direction = value;
    received = now;
    return true;
  }

  // Always stops, whoever asks. Older moves still on their way are then refused.
  void stop(uint32_t from, uint32_t number) {
    direction = 0;
    if (from != session) session = 0;  // a stranger's stop: someone has to claim the car again
    else if (newer(number, last)) last = number;
  }

  int poll(uint32_t now, bool connected) {
    if (!connected) session = 0;  // a link that comes back must be claimed again
    // Unsigned subtraction also works across millis() rollover.
    if (!connected || uint32_t(now - received) >= 500) direction = 0;
    return direction;
  }
};

// Digits only, so "-1", " 5" and numbers too big for 32 bits are refused instead of changed.
inline bool parseNumber(const char* text, uint32_t* out) {
  uint64_t value = 0;
  if (!*text) return false;
  for (; *text; ++text) {
    if (*text < '0' || *text > '9') return false;
    value = value * 10 + uint32_t(*text - '0');
    if (value > UINT32_MAX) return false;
  }
  *out = uint32_t(value);
  return true;
}

inline int motorPower(int speed, int offset) {
  if (speed <= 0) return 0;
  const int power = speed + offset; // speed 0..160, offset -32..32
  return power < 0 ? 0 : (power > 160 ? 160 : power);
}
