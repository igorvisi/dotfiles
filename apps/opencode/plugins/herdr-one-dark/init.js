// One Dark Flat - OpenCode GUI plugin (Psychoscript manifest format).
"use strict"

const plugin = require("@opencode/plugin")
const theme = require("./theme.js")

module.exports = plugin.defineWindow((ctx) => {
  ctx.AddTheme(theme)
})
