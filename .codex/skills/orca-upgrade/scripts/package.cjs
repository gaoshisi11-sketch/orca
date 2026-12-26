// Keep the official backup and previous build outputs outside app.asar.
const path = require('node:path')
const config = require(path.resolve('config/electron-builder.config.cjs'))
module.exports = {
  ...config,
  files: [...config.files, '!backup.noindex{,/**/*}', '!dist{,/**/*}', '!dist-*{,/**/*}']
}
