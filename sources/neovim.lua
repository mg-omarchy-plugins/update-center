-- Run by neovim.sh inside Neovim, with the user's own configuration.
local lazy = require("lazy")
local install = vim.env.MG_UPDATE_INSTALL ~= nil

local function mason_tools()
  -- Set up plainly: a configuration may install more tools when Mason starts,
  -- which is not what was asked for.
  local mason = require("lazy.core.config").plugins["mason.nvim"]
  if not mason then return {} end
  mason.config = function() require("mason").setup() end
  pcall(lazy.load, { plugins = { "mason.nvim" } })
  local ok, registry = pcall(require, "mason-registry")
  if not ok then return {} end
  local refreshed = false
  registry.refresh(function() refreshed = true end)
  vim.wait(60000, function() return refreshed end, 100)
  local tools = {}
  for _, package in ipairs(registry.get_installed_packages()) do
    local good, current = pcall(package.get_installed_version, package)
    local known, latest = pcall(package.get_latest_version, package)
    if good and known and current and latest and current ~= latest then
      table.insert(tools, { package = package, current = current, latest = latest })
    end
  end
  return tools
end

if install then
  lazy.update({ show = false, wait = true })
  local failed = false
  for name, plugin in pairs(require("lazy.core.config").plugins) do
    for _, task in ipairs(plugin._.tasks or {}) do
      if task:has_errors() then
        failed = true
        io.stdout:write(name .. ": " .. vim.trim(task:output() or "failed") .. "\n")
      end
    end
  end
  for _, tool in ipairs(mason_tools()) do
    io.stdout:write(tool.package.name .. " " .. tool.latest .. "\n")
    local finished, success = false, false
    tool.package:install({}, function(result) finished, success = true, result end)
    vim.wait(300000, function() return finished end, 100)
    failed = failed or not success
  end
  if failed then vim.cmd("cquit 1") end
  return
end

local lines = {}
lazy.check({ show = false, wait = true })
for name, plugin in pairs(require("lazy.core.config").plugins) do
  local updates = plugin._.updates
  if updates then
    local function short(at) return at and (at.version and tostring(at.version) or (at.commit or ""):sub(1, 7)) or "" end
    table.insert(lines, name .. "\t" .. short(updates.from) .. "\t" .. short(updates.to))
  end
end
for _, tool in ipairs(mason_tools()) do
  table.insert(lines, tool.package.name .. "\t" .. tool.current .. "\t" .. tool.latest)
end
table.sort(lines)
table.insert(lines, "done")
vim.fn.writefile(lines, vim.env.MG_UPDATE_OUTPUT)
