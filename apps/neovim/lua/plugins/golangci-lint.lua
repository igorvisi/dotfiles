local system_linter = "/usr/sbin/golangci-lint"
if vim.fn.executable(system_linter) ~= 1 then
  return {}
end

return {
  {
    "mfussenegger/nvim-lint",
    opts = {
      linters = {
        golangcilint = { cmd = system_linter },
      },
    },
  },
}
