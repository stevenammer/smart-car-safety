#include "safety.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>

int main() {
  // Timing: 500 ms after the last accepted move, or at once when the link drops.
  Drive d;
  assert(d.poll(0, true) == 0);
  uint32_t s = d.claim(7);
  assert(s == 7);
  assert(d.move(s, 1, 1, 100));
  assert(d.poll(599, true) == 1);
  assert(d.poll(600, true) == 0);
  assert(d.move(s, 2, 2, 700) && d.move(s, 3, 2, 1100));
  assert(d.poll(1599, true) == 2);
  assert(d.poll(1600, true) == 0);
  assert(d.move(s, 4, 3, 1700));
  assert(!d.move(s, 4, 3, 2100));  // a refused repeat doesn't buy more time
  assert(d.poll(2200, true) == 0);
  assert(d.move(s, 5, 4, UINT32_MAX - 199));
  assert(d.poll(299, true) == 4);
  assert(d.poll(300, true) == 0);

  // A link that drops and comes back needs a new claim.
  assert(d.move(s, 6, 1, 400));
  assert(d.poll(401, false) == 0);
  assert(!d.move(s, 7, 1, 402) && d.poll(402, true) == 0);

  // Late commands: the case this exists for.
  s = d.claim(8);
  assert(d.move(s, 1, 1, 1000));
  d.stop(s, 3);
  assert(!d.move(s, 2, 1, 1001) && d.poll(1001, true) == 0);
  assert(d.move(s, 4, 1, 1002));
  d.stop(s, 1);  // an old stop still stops
  assert(d.poll(1003, true) == 0);
  assert(!d.move(s, 4, 1, 1004));

  // Sessions: none after a restart, newest claim wins, anyone may stop.
  assert(!Drive().move(0, 1, 1, 0));
  uint32_t old = s;
  s = d.claim(old);
  assert(s != old && !d.move(old, 99, 1, 1005) && d.move(s, 1, 1, 1006));
  d.stop(old, 100);
  assert(d.poll(1007, true) == 0 && !d.move(s, 2, 1, 1008));
  assert(Drive().claim(0) == 1);
  Drive top;
  top.session = UINT32_MAX;
  assert(top.claim(0) == 1);

  // Command numbers wrap, and bad directions never move.
  s = d.claim(9);
  d.last = UINT32_MAX - 1;
  assert(d.move(s, 2, 1, 1100) && !d.move(s, UINT32_MAX, 1, 1101));
  for (int value : {-1, 0, 5, 99}) assert(!d.move(s, 50, value, 1102));

  uint32_t n = 42;
  assert(parseNumber("0", &n) && n == 0);
  assert(parseNumber("4294967295", &n) && n == UINT32_MAX);
  for (const char* bad : {"", "-1", " 5", "5 ", "+5", "0x1", "4294967296", "99999999999999999999999999"}) assert(!parseNumber(bad, &n));

  for (int speed = 0; speed <= 160; ++speed)
    for (int trim = -32; trim <= 32; ++trim) {
      int power = motorPower(speed, trim);
      assert(power >= 0 && power <= 160);
      if (!speed) assert(!power);
    }
  assert(motorPower(100, -12) == 88);
  puts("Safety tests passed");
}
