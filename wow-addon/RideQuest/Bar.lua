-- The Ride Quest bar: your main action bar (slots 1-12), laid out like the Zwift Ride.
-- It follows your form exactly like the main bar does (bear form shows the bear page),
-- so one controller button casts the elf spell in elf form and the bear spell in bear form.
-- Ride Quest presses its buttons with numpad / F14-F15 keys your laptop doesn't have:
-- controller button -> the button in the same place on screen. Drag spells onto it as usual.
-- /rq bar      move the bar (drag the handle, /rq bar again to lock)
-- /rq bar hide | show

-- input = Ride Quest's name for the controller button; slot = main bar slot (1-12);
-- key = what Ride Quest sends for "@bar" (keep in sync with ridequest/bar.py);
-- x, y = position in button widths, so the bar has the controller's shape.
RIDEQUEST_BAR_LAYOUT = {
  -- left hand: D-pad left/right (up and down stay movement keys), the shifter beside it
  {input = "left",             slot = 11, key = "F14",     label = "Left",  x = -4,   y = 0},
  {input = "right",            slot = 12, key = "F15",     label = "Right", x = -2,   y = 0},
  {input = "shift_up_left",    slot = 8,  key = "NUMPAD8", label = "L+",    x = -5.4, y = 1},
  {input = "shift_down_left",  slot = 9,  key = "NUMPAD9", label = "L-",    x = -5.4, y = 0},
  {input = "third_left",       slot = 10, key = "NUMPAD0", label = "L3",    x = -5.4, y = -1},
  -- right hand: Y / Z A / B diamond, the shifter beside it
  {input = "y",                slot = 3,  key = "NUMPAD3", label = "Y",     x = 3,    y = 1},
  {input = "z",                slot = 4,  key = "NUMPAD4", label = "Z",     x = 2,    y = 0},
  {input = "a",                slot = 1,  key = "NUMPAD1", label = "A",     x = 4,    y = 0},
  {input = "b",                slot = 2,  key = "NUMPAD2", label = "B",     x = 3,    y = -1},
  {input = "shift_up_right",   slot = 5,  key = "NUMPAD5", label = "R+",    x = 5.4,  y = 1},
  {input = "shift_down_right", slot = 6,  key = "NUMPAD6", label = "R-",    x = 5.4,  y = 0},
  {input = "third_right",      slot = 7,  key = "NUMPAD7", label = "R3",    x = 5.4,  y = -1},
}
-- Ride Quest's "@autorun" sends this key; the addon binds it to Start Autorun, so it
-- doesn't depend on (or clash with) your own keybinds. Keep in sync with ridequest/bar.py.
RIDEQUEST_AUTORUN_KEY = "F16"

-- D-pad up and down aren't buttons on the bar; just show where they are.
local MARKERS = {{label = "Up", x = -3, y = 1}, {label = "Down", x = -3, y = -1}}

-- Same pages as the main bar: forms (bonus bars), possess, then manual bar paging.
local PAGING = "[possessbar] 11; [bonusbar:5] 11; [bonusbar:1] 7; [bonusbar:2] 8; [bonusbar:3] 9; [bonusbar:4] 10; "
  .. "[bar:2] 2; [bar:3] 3; [bar:4] 4; [bar:5] 5; [bar:6] 6; 1"
local SIZE, GAP = 40, 8
local STEP = SIZE + GAP

local header = CreateFrame("Frame", "RideQuestBar", UIParent, "SecureHandlerStateTemplate")
header:SetSize(STEP * 12.5, STEP * 3.6)
header:SetPoint("BOTTOM", UIParent, "BOTTOM", 0, 190)
header:SetMovable(true)
header:SetClampedToScreen(true)
header:Execute([[ buttons = newtable() ]])

local function refresh(b)
  if b.UpdateAction then b:UpdateAction(true)
  elseif ActionButton_UpdateAction then ActionButton_UpdateAction(b)
  elseif ActionButton_Update then ActionButton_Update(b) end
end

local buttons = {}
for i, e in ipairs(RIDEQUEST_BAR_LAYOUT) do
  local x, y = e.x * STEP, e.y * STEP
  -- A faint backdrop and the controller label, so the shape shows even with empty slots.
  local back = header:CreateTexture(nil, "BACKGROUND")
  back:SetSize(SIZE + 4, SIZE + 4)
  back:SetPoint("CENTER", header, "CENTER", x, y)
  back:SetColorTexture(0, 0, 0, 0.35)
  local label = header:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
  label:SetPoint("TOP", back, "BOTTOM", 0, -1)
  label:SetText(e.label)

  local b = CreateFrame("CheckButton", "RideQuestBarButton" .. e.slot, header, "ActionBarButtonTemplate")
  b:SetID(e.slot)
  b:SetSize(SIZE, SIZE)
  b:SetPoint("CENTER", header, "CENTER", x, y)
  b:SetAttribute("type", "action")
  -- Blizzard's action buttons work out their slot as ID + (actionpage - 1) * 12 and only
  -- fall back to "action" without an ID, so set both on every page change.
  b:SetAttribute("actionpage", 1)
  b:SetAttribute("action", e.slot)
  -- Register both edges: the client then casts once, on down or up per your
  -- "cast on key down" setting. With only "AnyDown" it ignores the click entirely.
  b:RegisterForClicks("AnyUp", "AnyDown")
  b:HookScript("OnAttributeChanged", function(self, name)
    if name == "action" or name == "actionpage" then pcall(refresh, self) end
  end)
  header:SetFrameRef("b" .. i, b)
  header:Execute(([[ tinsert(buttons, self:GetFrameRef("b%d")) ]]):format(i))
  buttons[#buttons + 1] = {button = b, entry = e}
end

for _, m in ipairs(MARKERS) do
  local t = header:CreateFontString(nil, "OVERLAY", "GameFontDisableSmall")
  t:SetPoint("CENTER", header, "CENTER", m.x * STEP, m.y * STEP)
  t:SetText(m.label)
end

header:SetAttribute("_onstate-page", [[
  local page = tonumber(newstate) or 1
  for _, b in ipairs(buttons) do
    b:SetAttribute("actionpage", page)
    b:SetAttribute("action", (page - 1) * 12 + b:GetID())
  end
]])
RegisterStateDriver(header, "page", PAGING)

-- Bind Ride Quest's keys to the buttons. Override bindings leave your own keybinds alone,
-- but can only be set out of combat, so wait if needed.
local function bind()
  if InCombatLockdown() then return false end
  ClearOverrideBindings(header)
  for _, item in ipairs(buttons) do
    SetOverrideBindingClick(header, true, item.entry.key, item.button:GetName(), "LeftButton")
  end
  SetOverrideBinding(header, true, RIDEQUEST_AUTORUN_KEY, "STARTAUTORUN")
  return true
end

-- Moving the bar
local handle = CreateFrame("Frame", nil, header)
handle:SetSize(STEP * 2.5, 18)
handle:SetPoint("BOTTOM", header, "TOP", 0, 2)
handle:EnableMouse(true)
handle:RegisterForDrag("LeftButton")
local handleBg = handle:CreateTexture(nil, "BACKGROUND")
handleBg:SetAllPoints()
handleBg:SetColorTexture(0.9, 0.6, 0.2, 0.8)
local handleText = handle:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
handleText:SetPoint("CENTER")
handleText:SetText("Ride Quest bar: drag me")
handle:SetScript("OnDragStart", function() if not InCombatLockdown() then header:StartMoving() end end)
handle:SetScript("OnDragStop", function()
  header:StopMovingOrSizing()
  local point, _, relPoint, x, y = header:GetPoint()
  RideQuestDB = RideQuestDB or {}
  RideQuestDB.bar = RideQuestDB.bar or {}
  RideQuestDB.bar.pos = {point, relPoint, x, y}
end)
handle:Hide()

local function place()
  local pos = RideQuestDB and RideQuestDB.bar and RideQuestDB.bar.pos
  if pos then
    header:ClearAllPoints()
    header:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
  end
  if RideQuestDB and RideQuestDB.bar and RideQuestDB.bar.hidden then header:Hide() end
end

local pending = true
local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_LOGIN")
f:RegisterEvent("PLAYER_REGEN_ENABLED")
f:SetScript("OnEvent", function(_, ev)
  if ev == "PLAYER_LOGIN" then
    place()
    for _, item in ipairs(buttons) do pcall(refresh, item.button) end
  end
  if pending and bind() then pending = false end
end)

function RideQuestBarCommand(arg)
  if InCombatLockdown() then
    print("|cffe8a23cRide Quest|r: leave combat first.")
    return
  end
  RideQuestDB = RideQuestDB or {}
  RideQuestDB.bar = RideQuestDB.bar or {}
  if arg == "hide" then
    header:Hide()
    RideQuestDB.bar.hidden = true
  elseif arg == "show" then
    header:Show()
    RideQuestDB.bar.hidden = nil
  elseif handle:IsShown() then
    handle:Hide()
    print("|cffe8a23cRide Quest|r: bar locked.")
  else
    header:Show()
    RideQuestDB.bar.hidden = nil
    handle:Show()
    print("|cffe8a23cRide Quest|r: drag the orange handle to move the bar; /rq bar again to lock.")
  end
end
