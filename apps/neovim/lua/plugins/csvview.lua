return {
  {
    "hat0uma/csvview.nvim",
    cmd = { "CsvViewEnable", "CsvViewDisable", "CsvViewToggle", "CsvViewInfo" },
    opts = {},
    init = function()
      vim.api.nvim_create_autocmd("FileType", {
        group = vim.api.nvim_create_augroup("AutoCsvView", { clear = true }),
        pattern = { "csv", "tsv" },
        callback = function(event)
          require("csvview").enable(event.buf)
        end,
      })
    end,
  },
}
