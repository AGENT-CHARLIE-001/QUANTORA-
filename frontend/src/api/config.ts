import { configurationError } from './errors'

const LOOPBACK = /^(localhost|127(\.\d{1,3}){3}|\[::1\])$/

/** Returns the API origin. Contract paths already carry /api/v1, so the setting must not. */
export function parseBaseUrl(value: unknown): string {
  if (typeof value !== 'string' || value === '') {
    throw configurationError('VITE_API_BASE_URL is not set. Use an origin such as http://127.0.0.1:8001.')
  }
  const url = URL.canParse(value) ? new URL(value) : null
  // Comparing with the parsed origin refuses a path, credentials, query, fragment and stray spaces.
  if (!url || !/^https?:$/.test(url.protocol) || (value !== url.origin && value !== `${url.origin}/`)) {
    throw configurationError(
      'VITE_API_BASE_URL must be an origin only, such as http://127.0.0.1:8001, without /api/v1.',
    )
  }
  if (url.protocol === 'http:' && !LOOPBACK.test(url.hostname)) {
    throw configurationError('VITE_API_BASE_URL must use https unless the host is this computer.')
  }
  return url.origin
}
