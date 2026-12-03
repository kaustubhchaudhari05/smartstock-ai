import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useApi } from './useApi'

/** A promise the test resolves or rejects by hand. */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('useApi', () => {
  it('is loading, then shows the data', async () => {
    const load = vi.fn(() => Promise.resolve(['a']))
    const { result } = renderHook(() => useApi(load))
    expect(result.current).toMatchObject({ data: undefined, loading: true, error: undefined })
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data).toEqual(['a'])
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('shows an error and loads again on reload()', async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error('Server down')).mockResolvedValueOnce('ok')
    const { result } = renderHook(() => useApi(load))
    await waitFor(() => expect(result.current.error?.message).toBe('Server down'))
    expect(result.current.loading).toBe(false)

    act(() => result.current.reload())
    expect(result.current).toMatchObject({ loading: true, error: undefined }) // error hidden while retrying
    await waitFor(() => expect(result.current.data).toBe('ok'))
    expect(result.current.error).toBeUndefined()
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('keeps the previous data while a new refresh key loads (no flicker)', async () => {
    const second = deferred<string>()
    const load = vi.fn().mockResolvedValueOnce('first').mockReturnValueOnce(second.promise)
    const { result, rerender } = renderHook(({ key }) => useApi(load, key), { initialProps: { key: 1 } })
    await waitFor(() => expect(result.current.data).toBe('first'))

    rerender({ key: 2 })
    expect(result.current).toMatchObject({ data: 'first', loading: true })
    await act(async () => second.resolve('second'))
    expect(result.current).toMatchObject({ data: 'second', loading: false })
  })

  it('ignores a slow answer from a loader that was replaced', async () => {
    const slow = deferred<string>()
    const loadA = () => slow.promise
    const loadB = () => Promise.resolve('B')
    const { result, rerender } = renderHook(({ load }) => useApi(load), { initialProps: { load: loadA } })
    rerender({ load: loadB })
    await waitFor(() => expect(result.current.data).toBe('B'))
    await act(async () => slow.resolve('A (stale)'))
    expect(result.current.data).toBe('B')
  })
})
