import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, resolveApiBase } from './api'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('API base URL configuration', () => {
  it('uses localhost only for unconfigured development', () => {
    expect(resolveApiBase({ DEV: true, PROD: false })).toEqual({
      baseUrl: 'http://127.0.0.1:8001',
      error: null,
    })
  })

  it('requires an HTTPS API origin for production', () => {
    expect(
      resolveApiBase({
        DEV: false,
        PROD: true,
        VITE_API_BASE_URL: 'https://api.example.invalid/',
      }),
    ).toEqual({
      baseUrl: 'https://api.example.invalid',
      error: null,
    })
    expect(
      resolveApiBase({
        DEV: false,
        PROD: true,
        VITE_API_BASE_URL: '',
      }).error,
    ).toMatch(/Set VITE_API_BASE_URL/)
    expect(
      resolveApiBase({
        DEV: false,
        PROD: true,
        VITE_API_BASE_URL: 'http://api.example.invalid',
      }).error,
    ).toMatch(/must use HTTPS/)
  })

  it('rejects credentials and API paths instead of embedding them in requests', () => {
    for (const value of [
      'https://user:password@api.example.invalid',
      'https://@api.example.invalid',
      'https://api.example.invalid/backend',
    ]) {
      expect(
        resolveApiBase({
          DEV: false,
          PROD: true,
          VITE_API_BASE_URL: value,
        }).error,
      ).toMatch(/without credentials or a path/)
    }
  })

  it('returns a clear API error when no production URL is configured', async () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('PROD', true)
    vi.stubEnv('VITE_API_BASE_URL', '')
    vi.stubGlobal('fetch', vi.fn())
    const { apiRequest } = await import('./api')
    let requestError
    try {
      await apiRequest('/health')
    } catch (error) {
      requestError = error
    }
    expect(requestError).toBeInstanceOf(ApiError)
    expect(requestError.message).toContain('Set VITE_API_BASE_URL')
    expect(fetch).not.toHaveBeenCalled()
  })
})
