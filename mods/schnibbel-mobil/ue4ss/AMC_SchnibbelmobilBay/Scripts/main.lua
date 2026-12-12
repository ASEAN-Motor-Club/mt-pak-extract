-- AMC Schnibbelmobil - runtime dealer bay
--
-- The vehicle row and class ship inside the pak; only the selling point is created
-- here. A serialised DealerComponent cooked against an older build crashes the
-- client on world entry, so the bay is spawned from the native class instead and
-- retargeted at runtime. See motortown-vehicle-variant-add section 5.
--
-- Install: <MotorTown>/Binaries/Win64/Mods/AMC_SchnibbelmobilBay/{Scripts/main.lua,enabled.txt}

local MOD = "[Schnibbelmobil]"
local VEHICLE_CLASS = "/Game/Cars/Models/Atlas/Schnibbelmobil.Schnibbelmobil_C"
local VEHICLE_KEY   = "Schnibbelmobil"
local DONOR_KEY     = "Atlas_6x2_Semi"   -- find the forecourt that already sells the Atlas
local SIDE_OFFSET   = 900.0              -- cm beside the donor bay, so the two do not overlap
local RETRY_DELAY   = 4.0
local RETRIES       = 15

local function log(msg)
  print(MOD .. " " .. tostring(msg))
end

local function array_len(arr)
  local n = 0
  pcall(function() n = arr:GetArrayNum() end)
  return n
end

-- Prefer the bay that already sells the donor truck, so ours lands on the same
-- forecourt. Falls back to any dealer if that row is not on the map.
local function find_reference_dealer()
  local ok, actors = pcall(FindAllOf, "MTDealerVehicleSpawnPoint")
  if not ok or not actors then
    log("FindAllOf failed: " .. tostring(actors))
    return nil
  end

  local fallback = nil
  for _, actor in pairs(actors) do
    if actor and actor:IsValid() then
      fallback = fallback or actor
      local got, params = pcall(function() return actor.VehicleParams end)
      if got and params then
        for i = 1, array_len(params) do
          local ok2, param = pcall(function() return params[i] end)
          if ok2 and param then
            local key = tostring(param.VehicleKey or "")
            if key == DONOR_KEY then
              return actor
            end
          end
        end
      end
    end
  end
  return fallback
end

local function spawn_bay()
  local dealer_cls = StaticFindObject("/Script/MotorTown.MTDealerVehicleSpawnPoint")
  if not dealer_cls or not dealer_cls:IsValid() then
    log("dealer class not found")
    return false
  end

  local vehicle_cls = StaticFindObject(VEHICLE_CLASS)
  if not vehicle_cls or not vehicle_cls:IsValid() then
    log("vehicle class not found - is the pak enabled and the game restarted?")
    return false
  end

  local world = UEHelpers.GetWorld()
  if not world or not world:IsValid() then
    log("world not ready")
    return false
  end

  local ref = find_reference_dealer()
  if not ref then
    log("no dealer bay on the map to anchor to")
    return false
  end

  local base = ref:GetActorLocation()
  local rot = ref:GetActorRotation()
  local loc = { X = base.X + SIDE_OFFSET, Y = base.Y, Z = base.Z }

  local actor = world:SpawnActor(dealer_cls, loc, { Pitch = rot.Pitch, Yaw = rot.Yaw, Roll = rot.Roll })
  if not actor or not actor:IsValid() then
    log("SpawnActor returned nothing")
    return false
  end

  actor:SetVehicleClass(vehicle_cls)

  -- The row id the bay sells; SetVehicleClass alone leaves the key on whatever the
  -- class carries, which is the donor's name.
  pcall(function()
    local params = actor.VehicleParams
    if params and array_len(params) > 0 then
      params[1].VehicleKey = FName(VEHICLE_KEY)
    end
  end)

  log(string.format("bay spawned at %.0f,%.0f,%.0f", loc.X, loc.Y, loc.Z))
  return true
end

local attempts = 0
local function try_spawn()
  attempts = attempts + 1
  if attempts > RETRIES then
    log("gave up after " .. RETRIES .. " attempts")
    return
  end
  local ok, err = pcall(spawn_bay)
  if ok and err == true then
    return
  end
  if not ok then
    log("error: " .. tostring(err))
  end
  ExecuteWithDelay(RETRY_DELAY * 1000, try_spawn)
end

-- Dealer actors spawn with the world, so wait a few seconds rather than running at
-- script load.
ExecuteWithDelay(6000, try_spawn)
log("loader ready")
