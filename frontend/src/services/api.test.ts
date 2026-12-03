import { describe, expect, it, vi } from 'vitest'
import { ApiError, apiGet, apiPatch, toQueryString } from './api'

function mockFetch(response: Response | Error) {
  const fetchMock = vi.fn(() => (response instanceof Error ? Promise.reject(response) : Promise.resolve(response)))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (err) {
    expect(err).toBeInstanceOf(ApiError)
    return err as ApiError
  }
  throw new Error('expected the request to fail')
}

describe('toQueryString', () => {
  it('leaves out undefined, null and empty values', () => {
    expect(toQueryString({ search: 'mouse', category: '', supplier_id: undefined, x: null, limit: 25 })).toBe(
      '?search=mouse&limit=25',
    )
    expect(toQueryString({ include_inactive: false })).toBe('?include_inactive=false')
    expect(toQueryString({})).toBe('')
    expect(toQueryString()).toBe('')
  })

  it('encodes values', () => {
    expect(toQueryString({ search: 'a&b c' })).toBe('?search=a%26b+c')
  })
})

describe('requests', () => {
  it('GET calls /api with the query string and returns the JSON body', async () => {
    const fetchMock = mockFetch(json(200, [{ id: 1 }]))
    await expect(apiGet('/products', { search: 'wm' })).resolves.toEqual([{ id: 1 }])
    expect(fetchMock).toHaveBeenCalledWith('/api/products?search=wm', {
      method: 'GET',
      headers: { Accept: 'application/json' },
      body: undefined,
    })
  })

  it('sends JSON bodies', async () => {
    const fetchMock = mockFetch(json(200, {}))
    await apiPatch('/alerts/3', { status: 'ACKNOWLEDGED' })
    expect(fetchMock).toHaveBeenCalledWith('/api/alerts/3', {
      method: 'PATCH',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: '{"status":"ACKNOWLEDGED"}',
    })
  })
})

describe('error messages', () => {
  it("shows the backend's detail message", async () => {
    mockFetch(json(409, { detail: 'SKU WM-001 already exists' }))
    const err = await failure(apiGet('/products'))
    expect([err.status, err.message]).toEqual([409, 'SKU WM-001 already exists'])
  })

  it('shows the first validation error with its field', async () => {
    mockFetch(json(422, { detail: [{ loc: ['body', 'unit_cost'], msg: 'Input should be greater than 0' }] }))
    expect((await failure(apiGet('/products'))).message).toBe('unit_cost: Input should be greater than 0')
  })

  it('does not prefix whole-body validation errors with "body"', async () => {
    mockFetch(json(422, { detail: [{ loc: ['body'], msg: 'Field required' }] }))
    expect((await failure(apiGet('/products'))).message).toBe('Field required')
  })

  it.each([502, 503, 504])('explains a %s without a JSON body as the server not responding', async (status) => {
    mockFetch(new Response('Bad Gateway', { status }))
    const err = await failure(apiGet('/inventory'))
    expect(err.status).toBe(status)
    expect(err.message).toMatch(/SmartStock server is not responding.*backend is running/)
  })

  it('keeps a 503 JSON detail from the backend (e.g. AI not configured)', async () => {
    mockFetch(json(503, { detail: 'AI recommendations are not configured' }))
    expect((await failure(apiGet('/x'))).message).toBe('AI recommendations are not configured')
  })

  it('falls back to the status for other non-JSON errors', async () => {
    mockFetch(new Response('oops', { status: 500 }))
    expect((await failure(apiGet('/x'))).message).toBe('Request failed (500)')
  })

  it('reports an unreachable server as status 0', async () => {
    mockFetch(new TypeError('Failed to fetch'))
    const err = await failure(apiGet('/x'))
    expect([err.status, err.message]).toEqual([0, 'Cannot reach the SmartStock server'])
  })
})
