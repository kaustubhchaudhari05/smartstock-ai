// Starts Vitest from the canonical project path.
// On Windows a terminal opened in "d:\..." has a lower-case drive letter while resolved module
// paths use "D:\...". Vitest then loads itself twice and every test file fails with
// "Vitest failed to find the current suite". Running it from the canonical path avoids that.
import { spawnSync } from 'node:child_process'
import { realpathSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const root = realpathSync.native(fileURLToPath(new URL('..', import.meta.url)))
const vitest = realpathSync.native(fileURLToPath(new URL('../node_modules/vitest/vitest.mjs', import.meta.url)))
const result = spawnSync(process.execPath, [vitest, ...process.argv.slice(2)], { cwd: root, stdio: 'inherit' })
process.exit(result.status ?? 1)
