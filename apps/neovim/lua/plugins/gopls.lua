local local_gopls = vim.fn.expand("~/.local/bin/gopls")
if vim.fn.executable(local_gopls) ~= 1 then
  return {}
end

return {
  {
    "neovim/nvim-lspconfig",
    opts = {
      servers = {
        gopls = {
          -- Prefer the user-installed build for Go's newer export-data format.
          cmd = { local_gopls },
          mason = false,
        },
      },
    },
  },
}
