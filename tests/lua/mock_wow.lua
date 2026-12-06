-- A tiny stand-in for the WoW API, enough to load Bar.lua outside the game (tests/test_addon.py).
-- Secure snippets run as plain Lua; frames remember attributes, scripts and Show/Hide.
local restricted = {}
local function obj(name)
  local f = {attrs = {}, scripts = {}, refs = {}, name = name, id = 0, shown = true}
  local mt = {__index = function(t, k) return function() return t end end}
  setmetatable(f, mt)
  function f:SetAttribute(k, v) self.attrs[k] = v; if self.scripts.OnAttributeChanged then self.scripts.OnAttributeChanged(self, k, v) end end
  function f:GetAttribute(k) return self.attrs[k] end
  function f:HookScript(k, fn) self.scripts[k] = fn end
  function f:SetScript(k, fn) self.scripts[k] = fn end
  function f:SetID(i) self.id = i end
  function f:GetID() return self.id end
  function f:GetName() return self.name end
  function f:SetFrameRef(k, v) self.refs[k] = v end
  function f:GetFrameRef(k) return self.refs[k] end
  function f:Execute(code) local fn = load(code, "snippet", "t", setmetatable({self = self}, {__index = function(_, k) return restricted[k] or _G[k] end, __newindex = restricted})); fn() end
  function f:IsShown() return self.shown end
  function f:Show() self.shown = true end
  function f:Hide() self.shown = false end
  function f:UpdateAction() self.updated = (self.updated or 0) + 1 end
  function f:GetPoint() return "BOTTOM", nil, "BOTTOM", 10, 200 end
  if name then _G[name] = f end
  return f
end
CreateFrame = function(_, name) return obj(name) end
UIParent = obj()
newtable = function() return {} end
tinsert = table.insert
binds = {}
RegisterStateDriver = function(f, s, v) driver = v; local snippet = f.attrs["_onstate-" .. s]; f.fire = function(state) local fn = load(snippet, "s", "t", setmetatable({self = f, newstate = state}, {__index = function(_, k) return restricted[k] or _G[k] end})); fn() end; f.fire("1") end
SetOverrideBindingClick = function(owner, prio, key, name, button) binds[key] = name end
ClearOverrideBindings = function() binds = {} end
InCombatLockdown = function() return false end
print = function(...) io.write(table.concat({...}, " "), "\n") end

-- Bindings, per owner frame, so ClearOverrideBindings(owner) only clears that owner's keys.
owners = {}
SetOverrideBindingClick = function(o, p, k, name) binds[k] = name; owners[k] = o end
SetOverrideBinding = function(o, p, k, command) binds[k] = command; owners[k] = o end
ClearOverrideBindings = function(o) for k in pairs(binds) do if owners[k] == o then binds[k] = nil end end end
GetBindingAction = function(k) return binds[k] end
GetNumBindings = function() return 2 end
GetBinding = function(i) return ({"MOVEFORWARD", "INTERACTTARGET"})[i] end

-- Every frame made, so a test can fire events at them.
frames = {}
local cf = CreateFrame
CreateFrame = function(...) local f = cf(...); table.insert(frames, f); return f end
function fire(event) for _, f in ipairs(frames) do if f.scripts.OnEvent then f.scripts.OnEvent(f, event) end end end

-- Blizzard windows the paddles care about; Show/Hide run hooked OnShow/OnHide.
local function window(name)
  local f = CreateFrame("Frame", name)
  f.shown = false
  local hooks = {}
  function f:HookScript(k, fn) hooks[k] = fn end
  function f:Show() self.shown = true; if hooks.OnShow then hooks.OnShow() end end
  function f:Hide() self.shown = false; if hooks.OnHide then hooks.OnHide() end end
  return f
end
window("GossipFrame"); window("QuestFrame"); window("QuestFrameDetailPanel")

timers = {}
C_Timer = {After = function(_, fn) table.insert(timers, fn) end, NewTicker = function() end}
function runTimers() local t = timers; timers = {}; for _, fn in ipairs(t) do fn() end end
cvars = {SoftTargetInteract = "0"}
GetCVar = function(k) return cvars[k] end
SetCVar = function(k, v) cvars[k] = v end
HideUIPanel = function(f) f:Hide() end

-- What the paddles did, for the test to check.
log = {}
C_GossipInfo = {
  GetActiveQuests = function() return {{questID = 1, isComplete = false}, {questID = 2, isComplete = true}} end,
  GetAvailableQuests = function() return {} end,
  GetOptions = function() return {} end,
  SelectActiveQuest = function(id) table.insert(log, "active " .. id) end,
}
AcceptQuest = function() table.insert(log, "accept") end
