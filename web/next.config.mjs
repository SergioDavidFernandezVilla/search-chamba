import { existsSync, readFileSync } from 'node:fs'
import { parseEnv } from 'node:util'
const env = existsSync('../.env') ? parseEnv(readFileSync('../.env','utf8')) : {}
const url = process.env.NEXT_PUBLIC_API_URL || env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000'
export default { devIndicators:false, allowedDevOrigins:['127.0.0.1','localhost'],
 env:{NEXT_PUBLIC_API_URL:url.replace(/\/$/,'')} }
