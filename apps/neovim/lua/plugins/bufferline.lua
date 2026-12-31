return {
  {
    "akinsho/bufferline.nvim",
    opts = function(_, opts)
      opts.options.style_preset = require("bufferline").style_preset.minimal

      for _, offset in ipairs(opts.options.offsets) do
        if offset.filetype == "snacks_layout_box" then
          offset.highlight = "BufferLineFill"
        end
      end

      opts.highlights = vim.tbl_deep_extend("force", opts.highlights or {}, {
        indicator_selected = { fg = { highlight = "Function", attribute = "fg" } },
        tab_selected = { fg = { highlight = "Normal", attribute = "fg" } },
      })
    end,
  },
}
