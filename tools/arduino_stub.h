// Host-only Arduino API stub for syntax verification; NOT an actual Uno core.
#pragma once
#include <cstdint>
#define A0 14
#define A1 15
#define A2 16
#define A3 17
#define INPUT 0
#define DEFAULT 1
#define F(s) s
using uint8_t = std::uint8_t;
using uint16_t = std::uint16_t;
using uint32_t = std::uint32_t;
struct FakeSerial { void begin(int) {} void println(const char*) {} void println() {} void print(unsigned long) {} void print(int) {} void print(char) {} };
extern FakeSerial Serial;
inline void analogReference(int) {}
inline void pinMode(int,int) {}
inline int analogRead(int) { return 512; }
inline unsigned long millis() { return 0; }
