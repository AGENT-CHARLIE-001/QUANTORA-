import { afterEach, expect, test, vi } from 'vitest'
import { createClient } from '../../src/api/client'
import { parseBaseUrl } from '../../src/api/config'
import { failure } from './support'

afterEach(() => vi.unstubAllEnvs())

test.each([
  ['http://127.0.0.1:8001', 'http://127.0.0.1:8001'],
  ['http://127.0.0.1:8001/', 'http://127.0.0.1:8001'],
  ['http://localhost:8001', 'http://localhost:8001'],
  ['http://[::1]:8001', 'http://[::1]:8001'],
  ['https://quantora.example', 'https://quantora.example'],
])('accepts the origin %s', (value, origin) => {
  expect(parseBaseUrl(value)).toBe(origin)
})

test.each([
  undefined,
  '',
  'not a url',
  '/api/v1',
  'http://127.0.0.1:8001/api/v1',
  'http://127.0.0.1:8001/api/v1/',
  'http://127.0.0.1:8001//',
  'http://127.0.0.1:8001?',
  'http://127.0.0.1:8001?a=secret',
  'http://127.0.0.1:8001#',
  'http://user:secret@127.0.0.1:8001',
  ' http://127.0.0.1:8001',
  'ftp://127.0.0.1',
  'javascript:alert(1)',
  'file:///secret',
  'http://quantora.example',
  'http://192.168.1.5:8001',
  'http://0.0.0.0:8001',
  'http://127.0.0.1.evil.example',
  'http://localhost.evil.example',
])('refuses %s', async (value) => {
  expect(await failure(() => parseBaseUrl(value))).toMatchObject({ kind: 'configuration', outcomeUnknown: false })
})

test('the client reads VITE_API_BASE_URL', async () => {
  const urls: string[] = []
  const build = () =>
    createClient({
      credential: () => ({ bearer: 'unused' }),
      fetch: async (url) => {
        urls.push(String(url))
        return Response.json({ status: 'ready' })
      },
    })
  vi.stubEnv('VITE_API_BASE_URL', 'http://localhost:8001')
  await build().request('getHealth')
  expect(urls).toEqual(['http://localhost:8001/api/v1/health'])

  vi.stubEnv('VITE_API_BASE_URL', 'http://localhost:8001/api/v1')
  expect(await failure(build)).toMatchObject({ kind: 'configuration' })
  vi.stubEnv('VITE_API_BASE_URL', undefined)
  expect(await failure(build)).toMatchObject({ kind: 'configuration' })
})
