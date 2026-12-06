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
-- Ride Quest's actions that aren't bar buttons ("@autorun", "@target_enemy", ...) send one
-- of these keys, and the addon binds it to the WoW command, so they don't depend on (or
-- clash with) your own keybinds. Keep in sync with ADDON_ACTIONS in ridequest/bar.py.
RIDEQUEST_COMMAND_KEYS = {
  {action = "@autorun",       key = "F16", command = "STARTAUTORUN"},
  {action = "@target_enemy",  key = "F17", command = "TARGETNEARESTENEMY"},
  {action = "@target_friend", key = "F18", command = "TARGETNEARESTFRIEND"},
}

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
  for _, c in ipairs(RIDEQUEST_COMMAND_KEYS) do
    SetOverrideBinding(header, true, c.key, c.command)
  end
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

-- Right paddles: catch-alls for talking to NPCs ---------------------------------------
-- "@interact" (right in): with a quest, chat or loot window open it moves it on: accept
--   the quest, turn it in (taking the only reward), pick the next quest or chat line,
--   loot everything. With no window open it's WoW's Interact key: talk to, loot or open
--   what's in front of you or targeted.
-- "@back" (right out): closes or declines the open window; with none open, clears your target.
-- Keep in sync with ADDON_ACTIONS in ridequest/bar.py.
RIDEQUEST_INTERACT_KEYS = {
  {action = "@interact", key = "NUMPADPLUS"},
  {action = "@back",     key = "NUMPADMINUS"},
}
local INTERACT_KEY, BACK_KEY = RIDEQUEST_INTERACT_KEYS[1].key, RIDEQUEST_INTERACT_KEYS[2].key

-- Windows the paddles work on (the first one shown wins).
local PANELS = {"QuestFrame", "GossipFrame", "LootFrame", "MerchantFrame", "TaxiFrame",
  "MailFrame", "BankFrame", "ClassTrainerFrame", "TradeFrame"}
local function shown(name)
  local f = _G[name]
  return f and f:IsShown() and f
end
local function openPanel()
  for _, name in ipairs(PANELS) do
    if shown(name) then return name end
  end
end
local function say(text)
  if UIErrorsFrame then UIErrorsFrame:AddMessage(text, 1, 0.82, 0.2) else print(text) end
end

local function questGreeting()  -- an NPC with several quests, the old-style list
  local active, available = GetNumActiveQuests() or 0, GetNumAvailableQuests() or 0
  for i = 1, active do
    local _, done = GetActiveTitle(i)
    if done then SelectActiveQuest(i) return end
  end
  if available > 0 then SelectAvailableQuest(1) return end
  if active > 0 then SelectActiveQuest(1) return end
end

local function quest()
  if shown("QuestFrameDetailPanel") then AcceptQuest()
  elseif shown("QuestFrameProgressPanel") then
    if IsQuestCompletable() then CompleteQuest() else say("Quest isn't done yet. Right out closes it.") end
  elseif shown("QuestFrameRewardPanel") then
    local n = GetNumQuestChoices() or 0
    local pick = QuestInfoFrame and QuestInfoFrame.itemChoice or 0
    if n <= 1 then GetQuestReward(n)
    elseif pick > 0 then GetQuestReward(pick)
    else say("Pick a reward with the mouse, then press right in again.") end
  elseif shown("QuestFrameGreetingPanel") then questGreeting()
  end
end

local BINDER_ICON = 132052  -- "make this inn your home": never picked by the paddle
local function gossip()
  local G = C_GossipInfo
  for _, q in ipairs(G.GetActiveQuests() or {}) do
    if q.isComplete then G.SelectActiveQuest(q.questID) return end
  end
  local available = G.GetAvailableQuests() or {}
  if available[1] then G.SelectAvailableQuest(available[1].questID) return end
  for _, o in ipairs(G.GetOptions() or {}) do
    if o.type ~= "binder" and o.icon ~= BINDER_ICON then G.SelectOption(o.gossipOptionID) return end
  end
  local active = G.GetActiveQuests() or {}
  if active[1] then G.SelectActiveQuest(active[1].questID) return end
  say("Nothing to pick here. Right out closes it.")
end

local function advance()
  local panel = openPanel()
  if panel == "QuestFrame" then quest()
  elseif panel == "GossipFrame" then gossip()
  elseif panel == "LootFrame" then
    for i = GetNumLootItems(), 1, -1 do LootSlot(i) end
  elseif panel then say("Use the mouse here. Right out closes it.")
  end
end

local function backOut()
  local panel = openPanel()
  if panel == "LootFrame" then CloseLoot()
  elseif panel then HideUIPanel(_G[panel])  -- closing the window ends the conversation / declines
  end
end

local function button(name, fn)
  local b = CreateFrame("Button", name, UIParent)
  b:RegisterForClicks("AnyDown")
  b:SetScript("OnClick", function()
    local ok, err = pcall(fn)
    if not ok then say("Ride Quest: " .. tostring(err)) end
  end)
  return b
end
button("RideQuestAdvance", advance)
button("RideQuestBackOut", backOut)
local clear = CreateFrame("Button", "RideQuestClearTarget", UIParent, "SecureActionButtonTemplate")
clear:SetAttribute("type", "macro")
clear:SetAttribute("macrotext", "/cleartarget")
clear:RegisterForClicks("AnyUp", "AnyDown")

-- Which job the paddles have depends on whether a window is open, so swap their bindings
-- when one opens or closes (bindings can't change in combat: then it waits).
local owner = CreateFrame("Frame", "RideQuestInteractOwner", UIParent)
local mode, interactPending
local function bindInteract()
  if InCombatLockdown() then interactPending = true return end
  interactPending = nil
  local want = openPanel() and "window" or "world"
  if want == mode then return end
  ClearOverrideBindings(owner)
  if want == "window" then
    SetOverrideBindingClick(owner, true, INTERACT_KEY, "RideQuestAdvance")
    SetOverrideBindingClick(owner, true, BACK_KEY, "RideQuestBackOut")
  else
    SetOverrideBinding(owner, true, INTERACT_KEY, "INTERACTTARGET")
    SetOverrideBindingClick(owner, true, BACK_KEY, "RideQuestClearTarget", "LeftButton")
  end
  mode = want
end
local function soon() C_Timer.After(0, bindInteract) end

local function hasBinding(command)
  for i = 1, GetNumBindings() do
    if GetBinding(i) == command then return true end
  end
end

-- Each step on its own, so one failing (an API this WoW lacks) doesn't stop the rest;
-- /rq interact shows what happened.
RideQuestInteractLog = {}
local function step(what, fn)
  local ok, err = pcall(fn)
  RideQuestInteractLog[#RideQuestInteractLog + 1] = what .. ": " .. (ok and "ok" or tostring(err))
end

local function setupInteract()
  step("bind paddles", bindInteract)
  step("interact key", function()
    if not hasBinding("INTERACTTARGET") then
      print("|cffe8a23cRide Quest|r: this WoW has no Interact key; right in only works in quest/chat/loot windows.")
      error("no INTERACTTARGET binding")
    end
  end)
  -- Let Interact reach NPCs and objects in front of you without targeting them first.
  step("soft target", function()
    local soft = GetCVar("SoftTargetInteract")
    if soft == nil then error("no SoftTargetInteract setting") end
    if soft ~= "3" then
      SetCVar("SoftTargetInteract", "3")
      print("|cffe8a23cRide Quest|r: turned on interacting with what's in front of you (Soft Target Interact).")
    end
  end)
  step("watch windows", function()
    for _, name in ipairs(PANELS) do
      local f = _G[name]
      if f then f:HookScript("OnShow", soon); f:HookScript("OnHide", soon) end
    end
  end)
end

function RideQuestInteractReport()
  for _, line in ipairs(RideQuestInteractLog) do print("|cffe8a23cRide Quest|r " .. line) end
  print("|cffe8a23cRide Quest|r right in = " .. tostring(GetBindingAction(INTERACT_KEY, true))
    .. ", right out = " .. tostring(GetBindingAction(BACK_KEY, true)) .. ", mode = " .. tostring(mode))
end

local ev = CreateFrame("Frame")
for _, e in ipairs({"PLAYER_LOGIN", "PLAYER_REGEN_ENABLED", "GOSSIP_SHOW", "GOSSIP_CLOSED",
  "QUEST_GREETING", "QUEST_DETAIL", "QUEST_PROGRESS", "QUEST_COMPLETE", "QUEST_FINISHED",
  "LOOT_OPENED", "LOOT_CLOSED", "MERCHANT_SHOW", "MERCHANT_CLOSED", "TAXIMAP_OPENED",
  "TAXIMAP_CLOSED", "MAIL_SHOW", "MAIL_CLOSED", "BANKFRAME_OPENED", "BANKFRAME_CLOSED",
  "TRAINER_SHOW", "TRAINER_CLOSED", "TRADE_SHOW", "TRADE_CLOSED"}) do
  pcall(ev.RegisterEvent, ev, e)
end
ev:SetScript("OnEvent", function(_, e)
  if e == "PLAYER_LOGIN" then setupInteract()
  elseif e == "PLAYER_REGEN_ENABLED" then if interactPending then bindInteract() end
  else soon() end
end)
