-- Ride Quest route logger.
-- Every 2 s it notes where you are (only when you moved, or every 30 s), plus level,
-- XP and money. Quest turn-ins, level-ups and deaths are logged as events.
-- (No kill count: this client keeps the combat log away from addons.)
-- WoW writes this to disk on /reload or logout; Ride Quest reads it from
-- WTF/Account/<account>/SavedVariables/RideQuest.lua.

local KEEP_S = 3 * 24 * 3600   -- forget anything older than 3 days
local lastX, lastY, lastT = nil, nil, 0

local function db()
  RideQuestDB = RideQuestDB or {}
  RideQuestDB.points = RideQuestDB.points or {}
  RideQuestDB.events = RideQuestDB.events or {}
  RideQuestDB.maps = RideQuestDB.maps or {}
  return RideQuestDB
end

local function prune(list)
  local cutoff = time() - KEEP_S
  local keep = {}
  for _, s in ipairs(list) do
    local t = tonumber(s:match("^(%d+)"))
    if t and t >= cutoff then keep[#keep + 1] = s end
  end
  return keep
end

local function sample(force)
  local d = db()
  local mapID = C_Map.GetBestMapForUnit("player")
  if not mapID then return end
  local pos = C_Map.GetPlayerMapPosition(mapID, "player")
  if not pos then return end
  local x, y = pos:GetXY()
  local cont, world = C_Map.GetWorldPosFromMapPos(mapID, pos)
  local wx, wy = 0, 0
  if world then wx, wy = world:GetXY() else cont = -1 end
  local t = time()
  local moved = not lastX or math.abs(wx - lastX) + math.abs(wy - lastY) > 2
  if not (moved or force or t - lastT >= 30) then return end
  lastX, lastY, lastT = wx, wy, t
  if not d.maps[mapID] then
    local info = C_Map.GetMapInfo(mapID)
    d.maps[mapID] = info and info.name or "?"
  end
  d.points[#d.points + 1] = string.format("%d,%d,%.4f,%.4f,%d,%.1f,%.1f,%d,%d,%d,%d",
    t, mapID, x, y, cont or -1, wx, wy, UnitLevel("player"), UnitXP("player"),
    UnitXPMax("player"), GetMoney())
end

local function event(kind, value)
  local d = db()
  d.events[#d.events + 1] = string.format("%d,%s,%s", time(), kind, tostring(value or ""))
end

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("QUEST_TURNED_IN")
f:RegisterEvent("PLAYER_LEVEL_UP")
f:RegisterEvent("PLAYER_DEAD")
f:SetScript("OnEvent", function(_, ev, ...)
  if ev == "PLAYER_LOGIN" then
    local d = db()
    d.points = prune(d.points)
    d.events = prune(d.events)
    pcall(sample, true)
    C_Timer.NewTicker(2, function() pcall(sample, false) end)
  elseif ev == "QUEST_TURNED_IN" then
    event("quest", (...))
  elseif ev == "PLAYER_LEVEL_UP" then
    event("level", (...))
  elseif ev == "PLAYER_DEAD" then
    event("death", "")
  end
end)

SLASH_RIDEQUEST1 = "/rq"
SlashCmdList.RIDEQUEST = function(msg)
  local bar = msg and msg:lower():match("^%s*bar%s*(%a*)")
  if bar then
    if RideQuestBarCommand then RideQuestBarCommand(bar) else print("|cffe8a23cRide Quest|r: the bar isn't loaded; restart WoW once.") end
    return
  end
  if msg and msg:lower():match("^%s*interact") then
    if RideQuestInteractReport then RideQuestInteractReport() else print("|cffe8a23cRide Quest|r: the paddle setup didn't load (see the Lua error at login).") end
    return
  end
  if msg and msg:lower():match("^%s*probe") then
    RideQuestDB = RideQuestDB or {}
    if not RideQuestProbe then
      RideQuestDB.probe = {"probe missing: the addon stopped loading before it (see the Lua error at login)"}
      print("|cffe8a23cRide Quest|r: the probe didn't load. /reload and tell Claude what error shows.")
      return
    end
    local ok, err = pcall(RideQuestProbe, msg:lower():match("^%s*probe%s+(%a+)"))
    if not ok then
      RideQuestDB.probe = RideQuestDB.probe or {}
      table.insert(RideQuestDB.probe, "probe crashed: " .. tostring(err))
      print("|cffe8a23cRide Quest|r: probe error: " .. tostring(err))
    end
    return
  end
  local d = db()
  print(string.format("|cffe8a23cRide Quest|r: %d route points logged. Type /reload to hand them to Ride Quest.", #d.points))
end

-- /rq probe: finds out what this WoW client lets an addon do for the controller-shaped bar.
-- It checks, once, out of combat:
--   * the client version and gamepad API,
--   * whether an addon may create action buttons and bind keys to them,
--   * whether a bar can follow shapeshift forms (bar paging),
--   * which keys your current Ride Quest mappings are bound to,
-- and then listens: every key WoW receives is logged by the name WoW gives it, so
-- scripts/probe_keys.py can send F13-F20 and numpad keys and see which ones arrive.
-- Shift into a form and back while it listens, to see the bar page follow.
-- Results go to RideQuestDB.probe (lines of text); /reload writes them to disk.

local CANDIDATES = {
  "F13", "F14", "F15", "F16", "F17", "F18", "F19", "F20",
  "NUMPAD0", "NUMPAD1", "NUMPAD2", "NUMPAD3", "NUMPAD4", "NUMPAD5", "NUMPAD6", "NUMPAD7",
  "NUMPAD8", "NUMPAD9", "NUMPADDIVIDE", "NUMPADMULTIPLY", "NUMPADMINUS", "NUMPADPLUS",
  "NUMPADDECIMAL", "NUMPADEQUALS",
}
-- Keys your saved Ride Quest mappings send today (see ~/.ride-quest/config.json).
local CURRENT = {
  "CTRL-A", "CTRL-B", "CTRL-Y", "CTRL-Z", "CTRL-R", "CTRL-SHIFT-R", "CTRL-L", "CTRL-SHIFT-L",
  "CTRL-S", "ENTER", "CTRL-ENTER", "CTRL-BACKSPACE", "W", "A", "S", "D", "Q", "E",
  "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "SPACE", "TAB",
}
local PAGING = "[bonusbar:1] 7; [bonusbar:2] 8; [bonusbar:3] 9; [bonusbar:4] 10; 1"
local MAX_LINES = 400

local lines, armed, t0
local function out(fmt, ...)
  if #lines >= MAX_LINES then return end
  local ok, s = pcall(string.format, fmt, ...)
  lines[#lines + 1] = string.format("%6.2f %s", GetTime() - t0, ok and s or fmt)
end

local function try(label, fn)
  local ok, a, b = pcall(fn)
  if ok then
    out("%s: ok %s %s", label, tostring(a == nil and "" or a), tostring(b == nil and "" or b))
  else
    out("%s: ERROR %s", label, tostring(a))
  end
  return ok, a
end

local function names(t)
  local n = {}
  for k in pairs(t or {}) do n[#n + 1] = tostring(k) end
  table.sort(n)
  return table.concat(n, " ")
end

local function slots()
  -- Which action slots hold something, as ranges: "1-12 61-66".
  local parts, start = {}, nil
  for i = 1, 121 do
    local has = i <= 120 and HasAction(i)
    if has and not start then start = i end
    if not has and start then
      parts[#parts + 1] = start == i - 1 and tostring(start) or (start .. "-" .. (i - 1))
      start = nil
    end
  end
  return table.concat(parts, " ")
end

local function static_checks()
  local version, build, date, toc = GetBuildInfo()
  out("client %s build %s (%s) interface %s", tostring(version), tostring(build), tostring(date), tostring(toc))
  out("class %s, in combat %s", select(2, UnitClass("player")) or "?", tostring(InCombatLockdown()))

  -- Gamepad
  try("cvar GamePadEnable", function() return GetCVar("GamePadEnable") end)
  out("C_GamePad: %s", C_GamePad and names(C_GamePad) or "absent")
  if C_GamePad then
    try("C_GamePad.IsEnabled", function() return C_GamePad.IsEnabled and C_GamePad.IsEnabled() end)
    try("C_GamePad.GetActiveDeviceID", function() return C_GamePad.GetActiveDeviceID and C_GamePad.GetActiveDeviceID() end)
  end
  local pads = {}
  for k, v in pairs(_G) do
    if type(k) == "string" and type(v) == "table" and k:lower():find("gamepad") then
      pads[#pads + 1] = k
      if #pads >= 60 then break end
    end
  end
  table.sort(pads)
  out("globals with 'gamepad': %s", table.concat(pads, " "))

  -- Action bar facts
  try("action slots in use", slots)
  try("bonus bar offset / form", function() return GetBonusBarOffset(), GetShapeshiftForm() end)
  try("forms", function()
    local forms = {}
    for i = 1, GetNumShapeshiftForms() do
      local _, active, _, spellID = GetShapeshiftFormInfo(i)
      local name = "?"
      if spellID and C_Spell and C_Spell.GetSpellName then name = C_Spell.GetSpellName(spellID)
      elseif spellID and GetSpellInfo then name = GetSpellInfo(spellID) end
      forms[#forms + 1] = string.format("%d=%s%s", i, tostring(name), active and "*" or "")
    end
    return table.concat(forms, " ")
  end)
  try("paging macro now", function() return SecureCmdOptionParse(PAGING) end)

  -- What your current mappings do in WoW
  try("current bindings", function()
    for _, key in ipairs(CURRENT) do
      local action = GetBindingAction(key)
      out("binding %s = %s", key, action ~= "" and action or "(none)")
    end
  end)

  -- Can an addon build its own bar?
  try("SecureActionButton", function()
    local b = CreateFrame("Button", "RideQuestProbeAction", UIParent, "SecureActionButtonTemplate")
    b:SetAttribute("type", "action")
    b:SetAttribute("action", 1)
    return b:GetAttribute("action")
  end)
  try("ActionBarButtonTemplate", function()
    local b = CreateFrame("CheckButton", "RideQuestProbeBarButton", UIParent, "ActionBarButtonTemplate")
    b:SetAttribute("action", 1)
    b:Hide()
    return b:GetObjectType()
  end)
  try("state driver (bar paging)", function()
    local h = CreateFrame("Frame", "RideQuestProbePager", UIParent, "SecureHandlerStateTemplate")
    h:HookScript("OnAttributeChanged", function(_, name, value)
      if armed and name == "state-page" then out("page changed -> %s (form %s)", tostring(value), tostring(GetShapeshiftForm())) end
    end)
    RegisterStateDriver(h, "page", PAGING)
    return "registered"
  end)
  try("SetOverrideBindingClick", function()
    local ok = SetOverrideBindingClick(RideQuestProbePager or UIParent, false, "F20", "RideQuestProbeAction")
    local action = GetBindingAction("F20", true)
    ClearOverrideBindings(RideQuestProbePager or UIParent)
    return ok, action
  end)
end

-- Listening: log every key WoW receives, by its own name. The candidate keys are
-- bound to a do-nothing button so they can't trigger anything while we test.
local listener
local function listen(capture)
  if capture then
    local sink = CreateFrame("Button", "RideQuestProbeSink", UIParent)
    sink:SetScript("OnClick", function() end)
    local bound = 0
    for _, key in ipairs(CANDIDATES) do
      if pcall(SetOverrideBindingClick, sink, true, key, "RideQuestProbeSink") then bound = bound + 1 end
    end
    out("candidate keys captured: %d of %d", bound, #CANDIDATES)
  end

  listener = CreateFrame("Frame", "RideQuestProbeKeys", UIParent)
  local ok, err = pcall(function()
    listener:EnableKeyboard(true)
    listener:SetPropagateKeyboardInput(true)  -- see the key, then pass it on to WoW
  end)
  if not ok then
    out("key listener: ERROR %s", tostring(err))
    return
  end
  listener:SetScript("OnKeyDown", function(_, key)
    local mods = (IsControlKeyDown() and "CTRL-" or "") .. (IsAltKeyDown() and "ALT-" or "") .. (IsShiftKeyDown() and "SHIFT-" or "")
    out("key %s%s", mods, tostring(key))
  end)
  out("key listener: on")
end

local blocked = CreateFrame("Frame")
local watching = {}
for _, ev in ipairs({"ADDON_ACTION_BLOCKED", "ADDON_ACTION_FORBIDDEN"}) do
  -- An event this client doesn't have raises an error; skip it rather than stop loading.
  if pcall(blocked.RegisterEvent, blocked, ev) then watching[#watching + 1] = ev end
end
blocked:SetScript("OnEvent", function(_, ev, addon, fn)
  if armed then out("%s: %s %s", ev, tostring(addon), tostring(fn)) end
end)

-- /rq probe pad: WoW's own gamepad bars. Which buttons exist, which action slots they
-- show (and whether that follows your form), what the pad buttons are bound to, and
-- whether a keyboard key bound to one of those buttons presses it: NUMPAD5 is bound to
-- an empty gamepad button, so scripts/probe_keys.py --keys num5 can test it harmlessly.
local PAD_KEYS = {
  "PAD1", "PAD2", "PAD3", "PAD4", "PAD5", "PAD6", "PADDUP", "PADDDOWN", "PADDLEFT", "PADDRIGHT",
  "PADLSHOULDER", "PADRSHOULDER", "PADLTRIGGER", "PADRTRIGGER", "PADLSTICK", "PADRSTICK",
  "PADFORWARD", "PADBACK", "PADSYSTEM", "PADSOCIAL", "PADPADDLE1", "PADPADDLE2", "PADPADDLE3", "PADPADDLE4",
}
local PAD_TEST_KEY = "NUMPAD5"

local function short(name)
  return (name:gsub("^GamepadMainActionBarFramePageUnit", "main:"):gsub("^GamepadActionBarEditFramePageUnit", "edit:"))
end

local function pad_buttons(main_only)
  local list = {}
  for k, v in pairs(_G) do
    if type(k) == "string" and type(v) == "table" and k:match("^Gamepad.*ActionButton%d+$")
        and (not main_only or k:match("^GamepadMain")) then
      list[#list + 1] = k
    end
  end
  table.sort(list)
  return list
end

local function slot_of(b)
  local a = b.GetAttribute and b:GetAttribute("action")
  if not a and b.GetPagedID then a = b:GetPagedID() end
  if not a then a = b.action end
  return a
end

local function action_name(slot)
  if not slot or not HasAction(slot) then return "-" end
  local kind, id = GetActionInfo(slot)
  local name
  if kind == "spell" and id then
    name = (C_Spell and C_Spell.GetSpellName and C_Spell.GetSpellName(id)) or (GetSpellInfo and GetSpellInfo(id))
  elseif kind == "macro" and id then
    name = GetMacroInfo and GetMacroInfo(id)
  elseif kind == "item" and id then
    name = C_Item and C_Item.GetItemNameByID and C_Item.GetItemNameByID(id)
  end
  return tostring(kind) .. ":" .. tostring(name or id)
end

local function slot_map()
  local parts = {}
  for _, name in ipairs(pad_buttons(true)) do
    local ok, slot = pcall(slot_of, _G[name])
    parts[#parts + 1] = short(name):gsub("CenteredAnchor", ""):gsub("ActionBarActionButton", "#"):gsub("ActionButton", "#") .. "=" .. tostring(ok and slot or "?")
  end
  return table.concat(parts, " ")
end

local function pad_checks()
  local version, build, _, toc = GetBuildInfo()
  out("client %s build %s interface %s; form %s, bonus bar %s", tostring(version), tostring(build), tostring(toc),
    tostring(GetShapeshiftForm()), tostring(GetBonusBarOffset()))
  for _, cvar in ipairs({"GamePadEnable", "GamePadEmulateShift", "GamePadEmulateCtrl", "GamePadEmulateAlt"}) do
    try("cvar " .. cvar, function() return GetCVar(cvar) end)
  end
  try("devices", function()
    local ids = C_GamePad.GetAllDeviceIDs() or {}
    local parts = {}
    for _, id in ipairs(ids) do parts[#parts + 1] = tostring(id) end
    return "all=" .. table.concat(parts, ","), "active=" .. tostring(C_GamePad.GetActiveDeviceID())
  end)
  try("active device state", function()
    local st = C_GamePad.GetDeviceMappedState(C_GamePad.GetActiveDeviceID())
    return st and names(st) or "none"
  end)
  out("C_GamepadUI: %s", C_GamepadUI and names(C_GamepadUI) or "absent")
  try("pad bindings", function()
    for _, key in ipairs(PAD_KEYS) do
      local action = GetBindingAction(key)
      if action ~= "" then out("binding %s = %s", key, action) end
    end
  end)

  local test
  for _, name in ipairs(pad_buttons(false)) do
    local b = _G[name]
    local ok, info = pcall(function()
      local slot = slot_of(b)
      local hot = b.HotKey and b.HotKey.GetText and b.HotKey:GetText()
      if not test and name:match("^GamepadMain") and slot and not HasAction(slot) and b:IsProtected() then test = name end
      return string.format("%s %s protected=%s type=%s slot=%s shown=%s hotkey=%s %s", short(name),
        b:GetObjectType(), tostring(b:IsProtected()), tostring(b:GetAttribute("type")), tostring(slot),
        tostring(b:IsVisible()), tostring(hot), action_name(slot))
    end)
    out("%s", ok and info or (short(name) .. " ERROR " .. tostring(info)))
  end

  -- Does the gamepad bar follow your form? Log the slot map whenever the page can change.
  local watch = CreateFrame("Frame")
  for _, ev in ipairs({"UPDATE_SHAPESHIFT_FORM", "ACTIONBAR_PAGE_CHANGED", "UPDATE_BONUS_ACTIONBAR"}) do
    pcall(watch.RegisterEvent, watch, ev)
  end
  local last
  watch:SetScript("OnEvent", function(_, ev)
    local map = slot_map()
    if map ~= last then
      out("%s (form %s): %s", ev, tostring(GetShapeshiftForm()), map)
      last = map
    end
  end)
  last = slot_map()
  out("slot map now: %s", last)

  -- Can a keyboard key press a gamepad button?
  if not test then
    out("pad press test: no empty protected gamepad button found; skipped")
    return
  end
  local b = _G[test]
  b:HookScript("PreClick", function(_, button, down) out("pad press test: %s PreClick %s down=%s", short(test), tostring(button), tostring(down)) end)
  b:HookScript("OnClick", function(_, button, down) out("pad press test: %s clicked %s down=%s", short(test), tostring(button), tostring(down)) end)
  local owner = CreateFrame("Frame", "RideQuestProbePadOwner", UIParent)
  try("pad press test: bind " .. PAD_TEST_KEY .. " to " .. short(test), function()
    SetOverrideBindingClick(owner, true, PAD_TEST_KEY, test)
    return GetBindingAction(PAD_TEST_KEY, true)
  end)
end

function RideQuestProbe(mode)
  if InCombatLockdown() then
    print("|cffe8a23cRide Quest|r: leave combat first, then /rq probe.")
    return
  end
  if armed then
    print("|cffe8a23cRide Quest|r: the probe is already listening. /reload to save what it found.")
    return
  end
  lines, armed, t0 = {}, true, GetTime()
  RideQuestDB = RideQuestDB or {}
  RideQuestDB.probe = lines
  out("probe %s started %s; watching %s", mode or "", date("%Y-%m-%d %H:%M:%S"), table.concat(watching, " "))
  local ok, err = pcall(mode == "pad" and pad_checks or static_checks)
  if not ok then out("checks stopped: %s", tostring(err)) end
  ok, err = pcall(listen, mode ~= "pad")
  if not ok then out("listening failed: %s", tostring(err)) end
  print("|cffe8a23cRide Quest|r: probe running. Keep WoW in front (chat closed) while Ride Quest sends test keys; "
    .. "shift into a form and back; then /reload.")
end
