// SPDX-License-Identifier: MIT
//
// Pocket Cinema Flight Deck: headless EdgeTX simulator test.
//
// Compiled into EdgeTX's own native test binary (gtests-radio) for the
// RadioMaster Pocket target (PCB=X7 PCBREV=POCKET). It runs cinema.lua on the
// real EdgeTX Lua engine and LCD driver, drives the real firmware state
// (channel outputs, logical switch L1, CRSF telemetry sensors, timer 1),
// and writes every rendered frame as a 128x64 PGM file.
//
// Used by tools/edgetx-sim/run.sh; not part of the radio script.

#include <gtest/gtest.h>
#include <cstdio>
#include <cstdlib>
#include <string>

#include "gtests.h"
#include "simulcd.h"
#include "lua/lua_api.h"
#include "lua/lua_states.h"
#include "telemetry/crossfire.h"

extern "C" {
#include "lua.h"
#include "lauxlib.h"
}

void processCrossfireTelemetryValue(uint8_t index, int32_t value);
extern bool allowNewSensors;
extern tmr10ms_t luaCycleStart;
extern bool luaLcdAllowed;

namespace {

std::string outDir()
{
  const char* d = getenv("CINEMA_OUT");
  return d ? d : "/tmp";
}

// Like EdgeTX's Lua task, start a fresh 50 ms cycle before each call; the
// firmware's instruction hook only yields once a cycle overruns.
bool luaDo(const std::string& code)
{
  luaCycleStart = get_tmr10ms();
  if (luaL_dostring(lsScripts, code.c_str()) != LUA_OK) {
    ADD_FAILURE() << "Lua error: " << lua_tostring(lsScripts, -1);
    lua_pop(lsScripts, 1);
    return false;
  }
  return true;
}

// Count Lua VM instructions executed by a chunk (temporarily replaces the hook).
long long instrCount = 0;
void countHook(lua_State*, lua_Debug*) { instrCount++; }

long long luaInstructions(const std::string& code)
{
  lua_Hook oldHook = lua_gethook(lsScripts);
  int oldMask = lua_gethookmask(lsScripts);
  int oldCount = lua_gethookcount(lsScripts);
  instrCount = 0;
  lua_sethook(lsScripts, countHook, LUA_MASKCOUNT, 1);
  luaDo(code);
  lua_sethook(lsScripts, oldHook, oldMask, oldCount);
  return instrCount;
}

double luaNumber(const std::string& expr)
{
  luaDo("__n = " + expr);
  lua_getglobal(lsScripts, "__n");
  double v = lua_tonumber(lsScripts, -1);
  lua_pop(lsScripts, 1);
  return v;
}

bool pixel(int x, int y)
{
  return simuLcdBuf[x + (y / 8) * LCD_W] & (1 << (y % 8));
}

void dumpFrame(const std::string& name)
{
  std::string path = outDir() + "/" + name + ".pgm";
  FILE* f = fopen(path.c_str(), "wb");
  ASSERT_NE(f, nullptr) << path;
  fprintf(f, "P5\n%d %d\n255\n", LCD_W, LCD_H);
  for (int y = 0; y < LCD_H; y++)
    for (int x = 0; x < LCD_W; x++) fputc(pixel(x, y) ? 0 : 255, f);
  fclose(f);
}

int litPixels(int y0, int y1)
{
  int n = 0;
  for (int y = y0; y < y1; y++)
    for (int x = 0; x < LCD_W; x++) n += pixel(x, y);
  return n;
}

class Cinema : public EdgeTxTest
{
 protected:
  void SetUp() override
  {
    EdgeTxTest::SetUp();
    strncpy(g_model.header.name, "FPV QUAD", LEN_MODEL_NAME);
    // L1: CH5 > 40 (same shape as a typical arm switch setup)
    g_model.logicalSw[0].func = LS_FUNC_VPOS;
    g_model.logicalSw[0].v1 = MIXSRC_FIRST_CH + 4;
    g_model.logicalSw[0].v2 = 40;
    g_model.logicalSw[0].delay = 0;
    g_model.timers[0].mode = TMRMODE_ON;
    timersStates[0].val = 0;
    telemetryStreaming = 0;
    telemetryData.rssi.reset();
    allowNewSensors = true;
    g_tmr10ms = 1000;
    g_vbat100mV = 79;  // simulated TX battery input: 7.9 V

    luaInitMainState();
    luaInit();
    ASSERT_TRUE(luaDo("cinema = loadScript('/SCRIPTS/TELEMETRY/cinema.lua')()"));
    ASSERT_TRUE(luaDo("cinema.init()"));
    if (skipIntro) {
      frame();             // first visible frame starts the 3 s greeting
      g_tmr10ms += 310;    // let it expire so tests start on the live scene
    }
  }

  bool skipIntro = true;

  void setArmed(bool armed) { ex_chans[4] = armed ? 1024 : -1024; }
  void setTurtle(bool on) { ex_chans[6] = on ? 1024 : -1024; }

  void telemetry(bool on, int lq = 100, int battDeciVolt = 164, bool withBattery = true)
  {
    if (on) {
      telemetryStreaming = TELEMETRY_TIMEOUT10ms;
      telemetryData.rssi.set(lq);
      processCrossfireTelemetryValue(RX_QUALITY_INDEX, lq);
      if (withBattery) processCrossfireTelemetryValue(BATT_VOLTAGE_INDEX, battDeciVolt);
    } else {
      telemetryStreaming = 0;
      telemetryData.rssi.reset();
    }
  }

  // Advance 100 ms (one animation frame), evaluate L1, run the script.
  void frame(const std::string& dumpName = "")
  {
    g_tmr10ms += 10;
    evalLogicalSwitches();
    luaLcdAllowed = true;  // EdgeTX grants the LCD only to the visible telemetry script
    bool ok = luaDo("cinema.run(0)");
    luaLcdAllowed = false;
    ASSERT_TRUE(ok);
    lcdRefresh();
    if (!dumpName.empty()) dumpFrame(dumpName);
  }

  void clip(const std::string& prefix, int frames)
  {
    char buf[16];
    for (int i = 0; i < frames; i++) {
      snprintf(buf, sizeof(buf), "_%02d", i);
      frame(prefix + buf);
    }
  }
};

class CinemaIntro : public Cinema
{
 protected:
  void SetUp() override { skipIntro = false; Cinema::SetUp(); }
};

TEST_F(CinemaIntro, GreetingOnFirstDisplay)
{
  setArmed(false);
  setTurtle(false);
  telemetry(true, 100, 166);
  clip("intro", 30);
  EXPECT_GT(litPixels(9, 44), 60);  // hand drawn
}

TEST_F(CinemaIntro, GreetingNeverCoversTurtle)
{
  setTurtle(true);
  frame();
  // flashing caption is INVERS on most frames: the caption band must be mostly dark
  EXPECT_GT(litPixels(45, 53), 150);
}

TEST_F(Cinema, Disarmed_NoTelemetryYet)
{
  setArmed(false);
  setTurtle(false);
  timersStates[0].val = 0;
  clip("disarmed_notelem", 1);
  EXPECT_GT(litPixels(9, 44), 100);  // eyes drawn
}

TEST_F(Cinema, Disarmed)
{
  setArmed(false);
  setTurtle(false);
  telemetry(true, 100, 165);
  clip("disarmed", 48);
}

TEST_F(Cinema, Armed)
{
  telemetry(true, 97, 162);
  setArmed(true);
  setTurtle(false);
  timersStates[0].val = 83;
  clip("armed", 24);
}

TEST_F(Cinema, TurtleOverridesArmed)
{
  telemetry(true, 88, 158);
  setArmed(true);
  setTurtle(true);
  timersStates[0].val = 141;
  clip("turtle", 12);
}

TEST_F(Cinema, TelemetryLostThenRecovered)
{
  setArmed(true);
  telemetry(true, 95, 160);
  timersStates[0].val = 200;
  frame();
  telemetry(false);
  clip("lost", 20);
  telemetry(true, 74, 151);
  clip("recovered", 32);  // 3 s banner, then back to the armed radar
}

TEST_F(Cinema, MissingBatterySensor)
{
  setArmed(false);
  telemetry(true, 100, 0, /*withBattery=*/false);
  clip("nobattery", 1);
}

TEST_F(Cinema, TimerOff)
{
  g_model.timers[0].mode = TMRMODE_OFF;
  setArmed(false);
  clip("timeroff", 1);
}

// The model-name area of the header must look identical in every state,
// including the very first frame of each (regression: caption measurement
// once leaked into the header).
TEST_F(Cinema, HeaderStableAcrossStates)
{
  auto header = []() {
    std::string bits;
    for (int y = 0; y < 8; y++)
      for (int x = 0; x < 64; x++) bits += pixel(x, y) ? '1' : '0';
    return bits;
  };
  telemetry(true);
  frame();
  std::string ref = header();
  setArmed(true);   frame(); EXPECT_EQ(header(), ref) << "armed";
  setTurtle(true);  frame(); EXPECT_EQ(header(), ref) << "turtle";
  setTurtle(false); telemetry(false); frame(); EXPECT_EQ(header(), ref) << "lost";
  telemetry(true);  frame(); EXPECT_EQ(header(), ref) << "recovered";
}

// The script must not leak memory frame after frame (low overhead on radio).
TEST_F(Cinema, StableMemory)
{
  telemetry(true);
  setArmed(true);
  for (int i = 0; i < 50; i++) frame();
  luaDo("collectgarbage('collect')");
  double before = luaNumber("collectgarbage('count')");
  for (int i = 0; i < 500; i++) {
    setArmed(i % 100 < 50);
    setTurtle(i % 170 > 150);
    frame();
  }
  luaDo("collectgarbage('collect')");
  double after = luaNumber("collectgarbage('count')");
  printf("[cinema] Lua heap after warm-up %.1f KB, after 500 frames %.1f KB\n", before, after);
  EXPECT_LT(after - before, 2.0);
}

// Per-frame cost in Lua VM instructions, for every scene.
TEST_F(Cinema, FrameCost)
{
  struct { const char* name; bool tele, armed, turtle; } cases[] = {
    {"disarmed", true, false, false}, {"armed", true, true, false},
    {"turtle", true, true, true}, {"lost", false, true, false}};
  telemetry(true);
  frame();
  long long worst = 0;
  for (auto& c : cases) {
    telemetry(c.tele);
    setArmed(c.armed);
    setTurtle(c.turtle);
    long long maxI = 0;
    for (int i = 0; i < 48; i++) {
      g_tmr10ms += 10;
      evalLogicalSwitches();
      luaLcdAllowed = true;
      maxI = std::max(maxI, luaInstructions("cinema.run(0)"));
      luaLcdAllowed = false;
    }
    printf("[cinema] %-9s max %lld Lua instructions/frame\n", c.name, maxI);
    worst = std::max(worst, maxI);
  }
  EXPECT_LT(worst, 20000);  // comfortably inside one EdgeTX Lua cycle
}

}  // namespace
