--!nonstrict
-- Quick Accentuation service: owns the Python helper daemon.
--
-- Noctalia plugins run inside the compositor and cannot observe global key
-- holds, so the hold + Space gesture is detected by helper/*.py, which reads
-- /dev/input/event* without ever grabbing the device. This entry only starts
-- that process: the gesture engine lives in the helper, the UI in
-- panel.luau / config.luau.
--
-- Lifetime: noctalia.runStream ties the helper to this entry. Noctalia
-- terminates active streams when the script reloads, the entry is removed,
-- the plugin is disabled/uninstalled, or Noctalia stops. No pkill and no
-- process matching are needed, and one plugin instance cannot kill another.
--
-- runStream only accepts a shell string, so every dynamic path is
-- single-quoted. `exec` replaces the shell with python, making the daemon the
-- direct child that the runtime terminates.

local HELPER_REL = "helper/quick-accentuation-daemon.py"

local streamActive = false

local function log(msg)
    noctalia.log("[quick-accentuation] " .. msg)
end

local function notify(body)
    pcall(function()
        noctalia.notify("Quick Accentuation", body, "language")
    end)
end

-- POSIX single-quote: close, escaped quote, reopen. Handles apostrophes.
local function shellQuote(value)
    return "'" .. tostring(value):gsub("'", "'\\''") .. "'"
end

local function startHelper()
    if streamActive then
        return
    end

    local dir = noctalia.pluginDir()
    if not dir then
        log("plugin directory unavailable; helper not started")
        return
    end
    if not noctalia.commandExists("python3") then
        log("python3 not found on PATH")
        notify("python3 was not found. Install Python 3.11+ and reload the plugin.")
        return
    end
    if not noctalia.commandExists("wtype") then
        log("wtype not found on PATH")
        notify("wtype was not found. Install wtype, then reload the plugin.")
        return
    end

    local dataDir = noctalia.pluginDataDir() or dir
    local logFile = dataDir .. "/helper.log"
    local cmd = "QUICK_ACCENTUATION_LOG_FILE=" .. shellQuote(logFile)
        .. " exec python3 " .. shellQuote(dir .. "/" .. HELPER_REL)

    streamActive = noctalia.runStream(cmd, function(line)
        -- Surface failures in the Noctalia log; the helper never prints key
        -- content, only event types, counts and errors.
        if type(line) ~= "string" then
            return
        end
        if string.find(line, "no keyboard /dev/input", 1, true) then
            -- The most common first-install failure; the log alone is easy
            -- to miss, so tell the user what to fix.
            log(line)
            notify("No keyboard access. Add your user to the 'input' group, then log out and back in.")
        elseif string.find(line, "ERROR", 1, true) then
            log(line)
        end
    end)

    if streamActive then
        log("helper stream started (log: " .. logFile .. ")")
    else
        log("helper stream could not be started")
        notify("The helper could not start. Check the log in the plugin data folder.")
    end
end

function onEnable()
    startHelper()
end

-- Settings edits do not restart this entry: the helper polls settings.toml
-- and triggers.conf itself every ~2s. This retries only when no stream was
-- started in this script instance.
function onConfigChanged()
    startHelper()
end

-- Normal service startup (Noctalia start, plugin enable, script reload).
startHelper()
