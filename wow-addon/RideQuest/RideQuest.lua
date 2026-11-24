-- Ride Quest route logger.
-- Every 2 s it notes where you are (only when you moved, or every 30 s), plus level,
-- XP and money. Quest turn-ins, kills and deaths are logged as events.
-- WoW writes this to disk on /reload or logout; Ride Quest reads it from
-- WTF/Account/<account>/SavedVariables/RideQuest.lua.

local KEEP_S = 3 * 24 * 3600   -- forget anything older than 3 days
local lastX, lastY, lastT = nil, nil, 0
local playerGUID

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
f:RegisterEvent("COMBAT_LOG_EVENT_UNFILTERED")
f:SetScript("OnEvent", function(_, ev, ...)
  if ev == "PLAYER_LOGIN" then
    local d = db()
    d.points = prune(d.points)
    d.events = prune(d.events)
    playerGUID = UnitGUID("player")
    sample(true)
    C_Timer.NewTicker(2, function() sample(false) end)
  elseif ev == "QUEST_TURNED_IN" then
    event("quest", (...))
  elseif ev == "PLAYER_LEVEL_UP" then
    event("level", (...))
  elseif ev == "PLAYER_DEAD" then
    event("death", "")
  elseif ev == "COMBAT_LOG_EVENT_UNFILTERED" then
    local _, sub, _, src, _, _, _, _, destName = CombatLogGetCurrentEventInfo()
    if sub == "PARTY_KILL" and src == playerGUID then
      event("kill", (destName or ""):gsub(",", " "))
    end
  end
end)

SLASH_RIDEQUEST1 = "/rq"
SlashCmdList.RIDEQUEST = function()
  local d = db()
  print(string.format("|cffe8a23cRide Quest|r: %d route points logged. Type /reload to hand them to Ride Quest.", #d.points))
end
