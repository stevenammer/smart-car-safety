#include "safety.h"
#include <cassert>
#include <cstdio>

int main() {
  Drive d;
  assert(d.poll(0, true) == 0);
  d.command(1, 100);
  assert(d.poll(599, true) == 1);
  assert(d.poll(600, true) == 0);
  d.command(2, 700);
  d.command(2, 1100);
  assert(d.poll(1599, true) == 2);
  assert(d.poll(1600, true) == 0);
  d.command(3, 1700);
  assert(d.poll(1701, false) == 0);
  assert(d.poll(1702, true) == 0);
  d.command(4, 1800);
  d.command(5, 1801);
  assert(d.poll(1801, true) == 0);
  d.command(1, 1900);
  d.command(99, 1901);
  assert(d.poll(1901, true) == 0);
  d.command(4, UINT32_MAX - 199);
  assert(d.poll(299, true) == 4);
  assert(d.poll(300, true) == 0);
  for (int speed = 0; speed <= 160; ++speed)
    for (int trim = -32; trim <= 32; ++trim) {
      int power = motorPower(speed, trim);
      assert(power >= 0 && power <= 160);
      if (!speed) assert(!power);
    }
  assert(motorPower(100, -12) == 88);
  puts("Safety tests passed");
}
