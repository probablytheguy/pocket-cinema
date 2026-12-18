-- SPDX-License-Identifier: MIT
-- Logic tests for cinema.lua against a mock of the EdgeTX 2.12 Lua API.
-- Run:  lua tests/lua/test_cinema.lua   (Lua 5.3 or 5.4)
--
-- The mock mirrors firmware behaviour verified in the EdgeTX 2.12.6 source:
--  * getValue(<telemetry sensor>) returns 0 unless telemetry is streaming
--  * getRSSI() returns 0 unless telemetry is streaming
--  * only read-only functions exist; calling anything else raises an error
-- Pixel rendering is covered separately by tools/edgetx-sim (real firmware).

local SCRIPT = arg and arg[1] or "lua/SCRIPTS/TELEMETRY/cinema.lua"

-- ---- mock radio state ----------------------------------------------------
local R = {}
local function resetRadio()
  R.time = 1000
  R.streaming = false
  R.lq = 0
  R.sensors = {}           -- name -> {id=, value=}
  R.values = { ls1 = -1024, ch7 = -1024, sc = -1024, ["tx-voltage"] = 7.9 }
  R.timer = { mode = 1, value = 0 }
  R.name = "Test Quad"
  R.texts = {}
  R.lcdCalls = 0
  R.lcdAllowed = false
end

local nextId = 200
local function addSensor(name, value)
  if R.sensors[name] then R.sensors[name].value = value; return end
  nextId = nextId + 1
  R.sensors[name] = { id = nextId, value = value }
end

-- ---- strict sandbox --------------------------------------------------------
local function strict(name, t)
  return setmetatable(t, { __index = function(_, k) error("script used non-whitelisted API " .. name .. "." .. tostring(k), 2) end })
end

local function lcdFn(fn)
  return function(...)
    if not R.lcdAllowed then error("LCD drawn outside run()", 2) end
    R.lcdCalls = R.lcdCalls + 1
    if fn then return fn(...) end
  end
end

local lastX = 0
local env = {
  math = math, string = string, ipairs = ipairs, pairs = pairs, type = type,
  tostring = tostring, tonumber = tonumber,
  LCD_W = 128, LCD_H = 64,
  SMLSIZE = 0x100, MIDSIZE = 0x200, DBLSIZE = 0x300, INVERS = 0x01, BLINK = 0x1000, RIGHT = 0x04,
  BOLD = 0x20, SOLID = 0, DOTTED = 0x55, FORCE = 0x02, ERASE = 0x04, PREC1 = 0x10,
  getTime = function() return R.time end,
  getRSSI = function() return R.streaming and R.lq or 0, 45, 42 end,
  getFieldInfo = function(name)
    local s = R.sensors[name]
    if s then return { id = s.id, name = name } end
    return nil
  end,
  getValue = function(src)
    for name, s in pairs(R.sensors) do
      if src == s.id or src == name then return R.streaming and s.value or 0 end
    end
    local v = R.values[src]
    if v == nil then error("getValue on unknown source " .. tostring(src)) end
    return v
  end,
  model = strict("model", {
    getInfo = function() return { name = R.name } end,
    getTimer = function(i) assert(i == 0); return { mode = R.timer.mode, value = R.timer.value } end,
  }),
  lcd = strict("lcd", {
    clear = lcdFn(function() R.texts = {} end),
    drawText = lcdFn(function(x, y, s, f) R.texts[#R.texts + 1] = s; lastX = x + #s * 6 end),
    getLastPos = lcdFn(function() return lastX end),
    drawTimer = lcdFn(function(x, y, v) R.texts[#R.texts + 1] = string.format("%02d:%02d", v // 60, v % 60) end),
    drawLine = lcdFn(), drawPoint = lcdFn(), drawRectangle = lcdFn(), drawFilledRectangle = lcdFn(),
  }),
}
setmetatable(env, { __index = function(_, k) error("script used non-whitelisted global " .. tostring(k), 2) end })

-- ---- harness -------------------------------------------------------------
local chunk = assert(loadfile(SCRIPT, "t", env))
local script

local function load(keepIntro)
  resetRadio()
  script = chunk()
  script.init()
  if not keepIntro then
    -- show the screen once (starts the 3 s greeting), then let it expire
    R.lcdAllowed = true; script.run(0); R.lcdAllowed = false
    R.time = R.time + 310
  end
end

local function frame()
  R.time = R.time + 10
  R.lcdAllowed = true
  script.run(0)
  R.lcdAllowed = false
  return table.concat(R.texts, "|")
end

local function bg(n)
  for _ = 1, n or 1 do R.time = R.time + 10; script.background() end
end

local passed, failed = 0, 0
local function test(name, fn, keepIntro)
  local ok, err = pcall(function() load(keepIntro); fn() end)
  if ok then passed = passed + 1; print("ok   " .. name)
  else failed = failed + 1; print("FAIL " .. name .. ": " .. tostring(err)) end
end

local function has(screen, s) assert(screen:find(s, 1, true), "expected '" .. s .. "' in: " .. screen) end
local function hasnt(screen, s) assert(not screen:find(s, 1, true), "did not expect '" .. s .. "' in: " .. screen) end

local function connect(lq, bat)
  R.streaming = true
  R.lq = lq
  addSensor("RQly", lq)
  if bat then addSensor("RxBt", bat) end
  R.time = R.time + 400  -- let the sensor re-scan run
end

-- ---- tests ---------------------------------------------------------------
test("disarmed by default, no telemetry yet, no fabricated values", function()
  local s = frame()
  has(s, "NO DISASSEMBLE!")
  has(s, "TEST QUAD")
  has(s, "TX 7.9V")
  has(s, "BAT --")
  has(s, "LQ --")
  hasnt(s, "NEED INPUT")  -- never had telemetry, so it is not "lost"
end)

test("live telemetry values shown only while streaming", function()
  connect(97, 16.4)
  local s = frame()
  has(s, "BAT 16.4V")
  has(s, "LQ 97")
end)

test("armed via L1 shows radar caption", function()
  connect(100, 16.0)
  R.values.ls1 = 1024
  has(frame(), "FLIGHT ACTIVE")
end)

test("turtle via CH7 overrides armed", function()
  connect(100, 16.0)
  R.values.ls1 = 1024
  R.values.ch7 = 1024
  has(frame(), "PULL UP!")
end)

test("turtle via SC alone is detected", function()
  R.values.sc = 1024
  has(frame(), "PULL UP!")
end)

test("SC middle position is not turtle", function()
  R.values.sc = 0
  R.values.ch7 = 0
  has(frame(), "NO DISASSEMBLE!")
end)

test("telemetry lost after being seen; values blanked, not stale", function()
  connect(95, 15.9)
  R.values.ls1 = 1024
  frame()
  R.streaming = false
  local s = frame()
  has(s, "NEED INPUT!")
  has(s, "BAT --")
  has(s, "LQ --")
  hasnt(s, "15.9")
end)

test("recovered banner lasts ~3 s then returns to state", function()
  connect(95, 15.9)
  R.values.ls1 = 1024
  frame()
  R.streaming = false
  frame()
  R.streaming = true
  has(frame(), "NUMBER FIVE IS ALIVE!")
  for _ = 1, 25 do frame() end
  has(frame(), "NUMBER FIVE IS ALIVE!")
  for _ = 1, 6 do frame() end
  has(frame(), "FLIGHT ACTIVE")
end)

test("recovery detected in background while screen hidden", function()
  connect(90, 15.0)
  frame()
  R.streaming = false
  bg(5)
  R.streaming = true
  bg(1)
  has(frame(), "NUMBER FIVE IS ALIVE!")
end)

test("missing battery sensor shows --, LQ still shown", function()
  connect(88, nil)
  local s = frame()
  has(s, "BAT --")
  has(s, "LQ 88")
end)

test("sensors discovered later are picked up", function()
  R.streaming = true
  R.lq = 99
  frame()
  addSensor("RxBt", 12.6)
  addSensor("RQly", 99)
  R.time = R.time + 400
  has(frame(), "BAT 12.6V")
end)

test("FrSky VFAS used when RxBt absent", function()
  R.streaming = true
  R.lq = 80
  addSensor("VFAS", 11.1)
  R.time = R.time + 400
  has(frame(), "BAT 11.1V")
end)

test("timer shown when on, '--' when off", function()
  R.timer = { mode = 1, value = 125 }
  has(frame(), "02:05")
  R.timer = { mode = 0, value = 0 }
  has(frame(), "T1 --")
end)

test("background never draws", function()
  bg(20)  -- would raise "LCD drawn outside run()"
end)

test("long run: all states, no errors", function()
  connect(100, 16.8)
  for i = 1, 2000 do
    R.values.ls1 = (i % 300 < 150) and 1024 or -1024
    R.values.ch7 = (i % 500 > 470) and 1024 or -1024
    R.streaming = (i % 700 < 650)
    frame()
  end
end)

test("greeting shows on first display, then disarmed after 3 s", function()
  has(frame(), "HELLO, CUTIE PIE.")
  for _ = 1, 28 do frame() end
  has(frame(), "HELLO, CUTIE PIE.")
  frame()
  has(frame(), "NO DISASSEMBLE!")
end, true)

test("greeting starts when the screen is first shown, not at power-on", function()
  bg(100)  -- 1 s in the background (screen not visible)
  has(frame(), "HELLO, CUTIE PIE.")
end, true)

test("greeting never covers turtle, lost or armed", function()
  R.values.ch7 = 1024
  has(frame(), "PULL UP!")
  R.values.ch7 = -1024
  R.values.ls1 = 1024
  has(frame(), "FLIGHT ACTIVE")
end, true)

test("greeting keeps live data in header and footer", function()
  connect(99, 16.6)
  local s = frame()
  has(s, "HELLO, CUTIE PIE.")
  has(s, "BAT 16.6V")
  has(s, "TX 7.9V")
end, true)

test("greeting appears only once per power-on", function()
  frame()
  R.time = R.time + 400
  has(frame(), "NO DISASSEMBLE!")
  R.time = R.time + 100000
  hasnt(frame(), "HELLO")
end, true)

print(string.format("\n%d passed, %d failed", passed, failed))
os.exit(failed == 0 and 0 or 1)
