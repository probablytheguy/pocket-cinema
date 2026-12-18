-- SPDX-License-Identifier: MIT
-- Pocket Cinema Flight Deck: retro telemetry screen for 128x64 EdgeTX radios.
-- Install as /SCRIPTS/TELEMETRY/cinema.lua, then MODEL > DISPLAY > Screen: Script "cinema".
--
-- Strictly read-only: no model.set*, no outputs, no audio, no telemetry writes.
-- Never shows invented numbers: a value appears only while telemetry is
-- streaming and the sensor exists; otherwise "--".

-- ---- configuration -------------------------------------------------------
local ARM_SOURCE     = "ls1"   -- logical switch L1 (true = armed)
local TURTLE_CHANNEL = "ch7"   -- CH7 output, driven by SC
local TURTLE_SWITCH  = "sc"    -- SC position (down = +1024)
local TURTLE_ON      = 512     -- above +50% counts as turtle mode
local RECOVERED_TIME = 300     -- 10ms ticks the "alive" banner stays up (3 s)
local INTRO_TIME     = 300     -- greeting card on first display after power-on (3 s)
local SENSOR_RESCAN  = 300     -- re-look for missing sensors every 3 s
local BATT_SENSORS   = { "RxBt", "VFAS", "A1", "Batt" }
local LQ_SENSORS     = { "RQly" }

-- ---- state ---------------------------------------------------------------
local S_DISARMED, S_ARMED, S_TURTLE, S_LOST, S_RECOVERED, S_INTRO = 1, 2, 3, 4, 5, 6
local CAPTIONS = { "NO DISASSEMBLE!", "FLIGHT ACTIVE", "PULL UP!", "NEED INPUT!", "NUMBER FIVE IS ALIVE!",
                   "HELLO, CUTIE PIE." }

local modelName = "MODEL"
local battId, battName, lqId
local lastScan = -10000
local seenTelemetry = false
local wasStreaming = false
local recoveredUntil = 0
local introStart          -- set on the first visible frame
local widths = {}

-- precomputed geometry
local SIN, COS = {}, {}          -- 24-step sweep table
local RING = {}                  -- radar ring points
local RCX, RCY = 64, 26          -- radar center

local function buildTables()
  for i = 0, 23 do
    local a = i * math.pi / 12
    SIN[i], COS[i] = math.sin(a), math.cos(a)
  end
  -- solid outer ring (one point per degree step, de-duplicated) + sparse inner ring
  local seen = {}
  local function ringPoint(r, a)
    local x, y = math.floor(RCX + r * math.cos(a) + 0.5), math.floor(RCY + r * math.sin(a) + 0.5)
    local k = x * 64 + y
    if not seen[k] then seen[k] = true; RING[#RING + 1] = { x, y } end
  end
  for i = 0, 119 do ringPoint(16, i * math.pi / 60) end
  for i = 0, 11 do ringPoint(8, i * math.pi / 6) end
end

-- ---- helpers -------------------------------------------------------------
local function findSensor(list)
  for _, name in ipairs(list) do
    local info = getFieldInfo(name)
    if info then return info.id, name end
  end
  return nil
end

local function scanSensors(now)
  if now - lastScan < SENSOR_RESCAN then return end
  lastScan = now
  if not battId then battId, battName = findSensor(BATT_SENSORS) end
  if not lqId then lqId = findSensor(LQ_SENSORS) end
end

local function streaming()
  -- getRSSI() returns 0 whenever EdgeTX is not receiving telemetry.
  return getRSSI() > 0
end

-- Caption widths are measured once, with the real font, before the first
-- lcd.clear() of a frame (INVERS/BLINK do not change width).
local function measureCaptions()
  for i = 1, #CAPTIONS do
    lcd.drawText(0, 0, CAPTIONS[i], 0)
    widths[i] = lcd.getLastPos()
  end
end

local function centerCaption(y, state, flags)
  lcd.drawText(math.floor((LCD_W - widths[state]) / 2), y, CAPTIONS[state], flags)
end

-- ---- state machine (runs in background too) ------------------------------
local function update()
  local now = getTime()
  scanSensors(now)
  local live = streaming()
  if live then
    if seenTelemetry and not wasStreaming then recoveredUntil = now + RECOVERED_TIME end
    seenTelemetry = true
  end
  wasStreaming = live
  return now, live
end

local function currentState(now, live)
  if now < recoveredUntil then return S_RECOVERED end
  if seenTelemetry and not live then return S_LOST end
  if getValue(TURTLE_CHANNEL) > TURTLE_ON or getValue(TURTLE_SWITCH) > TURTLE_ON then return S_TURTLE end
  if getValue(ARM_SOURCE) > 0 then return S_ARMED end
  -- the greeting only ever replaces the disarmed scene, never a warning state
  if now - introStart < INTRO_TIME then return S_INTRO end
  return S_DISARMED
end

-- ---- scenes (f = animation frame at 10 fps) ------------------------------
local LOOK = { 0, 0, 1, 2, 2, 2, 1, 0, 0, 0, -1, -2, -2, -2, -1, 0 }

local function eye(x, y, look, lid)
  lcd.drawRectangle(x, y, 24, 18)
  lcd.drawRectangle(x + 2, y + 2, 20, 14)
  lcd.drawFilledRectangle(x + 9 + look * 2, y + 6, 6, 6)
  lcd.drawPoint(x + 10 + look * 2, y + 7, ERASE)        -- glint
  if lid > 0 then lcd.drawFilledRectangle(x + 1, y + 1, 22, lid) end
  lcd.drawLine(x + 2, y - 2, x + 21, y - 4 + (lid > 8 and 2 or 0), SOLID, FORCE) -- brow
end

local function sceneDisarmed(f)
  local look = LOOK[(f % 48) // 3 + 1]
  local b = f % 40
  local lid = (b == 0 or b == 3) and 8 or (b == 1 or b == 2) and 16 or 0
  eye(33, 14, look, lid)
  eye(71, 14, look, lid)
  lcd.drawFilledRectangle(57, 21, 14, 3)                 -- bridge
  lcd.drawLine(63, 32, 63, 40, SOLID, FORCE)             -- neck
  lcd.drawLine(65, 32, 65, 40, SOLID, FORCE)
  lcd.drawLine(52, 41, 76, 41, SOLID, FORCE)
end

local BLIPS = { { 3, 9 }, { 9, 13 }, { 16, 5 }, { 20, 12 } } -- {sweep step, radius}

local function sceneArmed(f)
  local step = f % 24
  for i = 1, #RING do lcd.drawPoint(RING[i][1], RING[i][2]) end
  -- compass ticks
  lcd.drawLine(RCX, RCY - 18, RCX, RCY - 15, SOLID, FORCE)
  lcd.drawLine(RCX, RCY + 15, RCX, RCY + 18, SOLID, FORCE)
  lcd.drawLine(RCX - 18, RCY, RCX - 15, RCY, SOLID, FORCE)
  lcd.drawLine(RCX + 15, RCY, RCX + 18, RCY, SOLID, FORCE)
  lcd.drawFilledRectangle(RCX - 1, RCY - 1, 3, 3)
  -- sweep with a two-line fading trail
  local t2, t1 = (step + 22) % 24, (step + 23) % 24
  lcd.drawLine(RCX, RCY, RCX + math.floor(14 * COS[t2] + 0.5), RCY + math.floor(14 * SIN[t2] + 0.5), DOTTED, FORCE)
  lcd.drawLine(RCX, RCY, RCX + math.floor(15 * COS[t1] + 0.5), RCY + math.floor(15 * SIN[t1] + 0.5), DOTTED, FORCE)
  lcd.drawLine(RCX, RCY, RCX + math.floor(15 * COS[step] + 0.5), RCY + math.floor(15 * SIN[step] + 0.5), SOLID, FORCE)
  for i = 1, #BLIPS do
    local age = (step - BLIPS[i][1]) % 24
    if age < 10 then
      local s, r = BLIPS[i][1], BLIPS[i][2]
      local x, y = RCX + math.floor(r * COS[s] + 0.5), RCY + math.floor(r * SIN[s] + 0.5)
      if age < 5 then lcd.drawFilledRectangle(x - 1, y - 1, 3, 3) else lcd.drawPoint(x, y) end
    end
  end
  -- side readouts: scrolling altitude-style ladders
  for i = 0, 3 do
    local y = 12 + ((i * 8 + f) % 32)
    lcd.drawLine(30, y, 36, y, SOLID, FORCE)
    lcd.drawLine(92, 43 - (y - 12), 98, 43 - (y - 12), SOLID, FORCE)
  end
  lcd.drawLine(28, 11, 28, 42, SOLID, FORCE)
  lcd.drawLine(100, 11, 100, 42, SOLID, FORCE)
end

local function prop(cx, cy, f, phase)
  lcd.drawLine(cx, cy - 2, cx, cy, SOLID, FORCE)          -- motor shaft
  if (f + phase) % 2 == 0 then
    lcd.drawFilledRectangle(cx - 7, cy + 1, 15, 2)       -- blades side-on
  else
    lcd.drawLine(cx - 4, cy + 1, cx + 4, cy + 2, SOLID, FORCE) -- blades turning
    lcd.drawLine(cx - 4, cy + 2, cx + 4, cy + 1, SOLID, FORCE)
  end
end

local function sceneTurtle(f)
  local bob = (f % 8 < 4) and 0 or 1
  local y = 16 + bob
  -- inverted quad: body on top, motors and props underneath
  lcd.drawFilledRectangle(56, y, 16, 6)
  lcd.drawPoint(58, y + 2, ERASE); lcd.drawPoint(69, y + 2, ERASE)
  lcd.drawLine(56, y + 6, 44, y + 12, SOLID, FORCE)
  lcd.drawLine(71, y + 6, 83, y + 12, SOLID, FORCE)
  lcd.drawFilledRectangle(41, y + 12, 6, 4)
  lcd.drawFilledRectangle(81, y + 12, 6, 4)
  prop(44, y + 18, f, 0)
  prop(84, y + 18, f, 1)
  -- ground line above (upside-down world) and flip arrows
  lcd.drawLine(30, 12, 98, 12, DOTTED, FORCE)
  if f % 6 < 3 then
    lcd.drawLine(30, 38, 30, 26, SOLID, FORCE); lcd.drawLine(27, 29, 30, 26, SOLID, FORCE); lcd.drawLine(33, 29, 30, 26, SOLID, FORCE)
    lcd.drawLine(98, 38, 98, 26, SOLID, FORCE); lcd.drawLine(95, 29, 98, 26, SOLID, FORCE); lcd.drawLine(101, 29, 98, 26, SOLID, FORCE)
  end
end

local function bars(x, y, n, broken, f)
  for i = 0, 4 do
    local h = 4 + i * 5
    local bx = x + i * 7
    if i < n then
      local drop = 0
      if broken and i >= 2 then drop = (f + i * 3) % 12 end
      if drop < 9 then lcd.drawFilledRectangle(bx, y - h + drop, 5, h - drop) end
    else
      lcd.drawRectangle(bx, y - h, 5, h)
    end
  end
end

local function sceneLost(f)
  bars(36, 40, 5, true, f)
  -- crack through the bars
  local cx = { 34, 44, 48, 58, 62, 72 }
  local cy = { 14, 22, 18, 30, 26, 38 }
  for i = 1, #cx - 1 do lcd.drawLine(cx[i], cy[i], cx[i + 1], cy[i + 1], SOLID, ERASE) end
  -- antenna with blinking X
  lcd.drawLine(84, 40, 84, 20, SOLID, FORCE)
  lcd.drawLine(80, 16, 84, 20, SOLID, FORCE); lcd.drawLine(88, 16, 84, 20, SOLID, FORCE)
  if f % 10 < 6 then
    lcd.drawLine(90, 14, 100, 24, SOLID, FORCE); lcd.drawLine(100, 14, 90, 24, SOLID, FORCE)
  end
  local s = (f % 3) - 1                                  -- static noise
  for i = 0, 5 do lcd.drawPoint(92 + ((i * 7 + f * 3) % 14), 30 + ((i * 5 + f) % 10) + s) end
end

local function sceneRecovered(f, now)
  local n = math.min(5, 1 + (RECOVERED_TIME - (recoveredUntil - now)) // 30)
  bars(46, 40, n, false, f)
end

-- greeting: an original waving pixel hand with floating hearts
local WAVE = { 0, 1, 2, 1, 0, -1, -2, -1 }
local FINGERS = { { 0, 9 }, { 4, 11 }, { 8, 11 }, { 12, 9 } } -- {x offset, height}

local function heart(x, y)
  lcd.drawLine(x, y, x + 1, y, SOLID, FORCE); lcd.drawLine(x + 3, y, x + 4, y, SOLID, FORCE)
  lcd.drawLine(x - 1, y + 1, x + 5, y + 1, SOLID, FORCE)
  lcd.drawLine(x, y + 2, x + 4, y + 2, SOLID, FORCE)
  lcd.drawLine(x + 1, y + 3, x + 3, y + 3, SOLID, FORCE)
  lcd.drawPoint(x + 2, y + 4)
end

local function sceneIntro(f)
  local dx = WAVE[f % 8 + 1]
  local px, py = 57 + dx, 25
  for i = 1, #FINGERS do
    local fx, h = px + FINGERS[i][1], FINGERS[i][2]
    lcd.drawFilledRectangle(fx, py - h + 1, 3, h)
  end
  lcd.drawFilledRectangle(px - 1, py, 17, 10)                  -- palm
  lcd.drawLine(px - 1, py + 3, px - 6, py - 2, SOLID, FORCE)    -- thumb
  lcd.drawLine(px - 1, py + 4, px - 6, py - 1, SOLID, FORCE)
  lcd.drawFilledRectangle(px + 3, py + 10, 9, 5)                -- wrist
  for i = 1, 3 do lcd.drawPoint(px + 1 + i * 3, py + 3, ERASE) end -- knuckle creases
  -- motion lines on the side the hand is moving towards
  if dx > 0 or (dx == 0 and f % 8 == 0) then
    lcd.drawLine(px + 19, py - 8, px + 21, py - 4, SOLID, FORCE)
    lcd.drawLine(px + 22, py - 6, px + 24, py - 2, SOLID, FORCE)
  else
    lcd.drawLine(px - 8, py - 8, px - 10, py - 4, SOLID, FORCE)
    lcd.drawLine(px - 11, py - 6, px - 13, py - 2, SOLID, FORCE)
  end
  heart(88, 38 - (f * 2) % 28)
  heart(34, 38 - (f * 2 + 14) % 28)
end

local SCENES = { sceneDisarmed, sceneArmed, sceneTurtle, sceneLost, sceneRecovered, sceneIntro }

-- ---- data panels ---------------------------------------------------------
local function drawHeader()
  lcd.drawFilledRectangle(0, 0, LCD_W, 8)
  lcd.drawText(2, 1, modelName, SMLSIZE + INVERS)
  local tx = getValue("tx-voltage")
  if tx and tx > 0 then
    lcd.drawText(LCD_W - 2, 1, string.format("TX %.1fV", tx), SMLSIZE + INVERS + RIGHT)
  else
    lcd.drawText(LCD_W - 2, 1, "TX --", SMLSIZE + INVERS + RIGHT)
  end
end

local function drawFooter(live)
  lcd.drawLine(0, 54, LCD_W - 1, 54, SOLID, FORCE)
  local bat = (live and battId) and getValue(battId) or nil
  if bat and bat > 0 then
    lcd.drawText(1, 57, string.format("BAT %.1fV", bat), SMLSIZE)
  else
    lcd.drawText(1, 57, "BAT --", SMLSIZE)
  end
  local lq = (live and lqId) and getValue(lqId) or nil
  if lq and lq > 0 then
    lcd.drawText(52, 57, string.format("LQ %d", math.floor(lq)), SMLSIZE)
  else
    lcd.drawText(52, 57, "LQ --", SMLSIZE)
  end
  local t = model.getTimer(0)
  if t and t.mode ~= 0 then
    lcd.drawTimer(LCD_W - 1, 57, t.value, SMLSIZE + RIGHT)
  else
    lcd.drawText(LCD_W - 1, 57, "T1 --", SMLSIZE + RIGHT)
  end
end

-- ---- EdgeTX entry points -------------------------------------------------
local function init()
  buildTables()
  local info = model.getInfo()
  if info and info.name and info.name ~= "" then modelName = string.upper(info.name) end
end

local function background()
  update()
end

local function run(event)
  local now, live = update()
  if not introStart then introStart = now end
  local state = currentState(now, live)
  if not widths[1] then measureCaptions() end
  lcd.clear()
  local f = now // 10
  drawHeader()
  SCENES[state](f, now)
  if state == S_LOST or state == S_TURTLE then
    if f % 10 < 7 then centerCaption(45, state, INVERS) end
  else
    centerCaption(45, state, 0)
  end
  drawFooter(live)
  return 0
end

return { init = init, background = background, run = run }
