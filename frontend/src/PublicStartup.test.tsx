// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fetchArtifact, getRuns, readSession, submitExperiment, type Settings } from './api'
import { SessionGate } from './SessionGate'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
})

function hosted(fetcher: ReturnType<typeof vi.fn>) {
  vi.stubEnv('VITE_PUBLIC_MODE', 'true')
  vi.stubGlobal('fetch', fetcher)
  vi.useFakeTimers()
}

it('recovers from a loading page, timeout and 503 without unbounded polling', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response('<html>', { headers: { 'Content-Type': 'text/html' } }))
    .mockRejectedValueOnce(new DOMException('Timeout', 'TimeoutError'))
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json([]))
  hosted(fetcher)
  const result = getRuns()
  await vi.advanceTimersByTimeAsync(14000)
  expect(await result).toEqual([])
  expect(fetcher).toHaveBeenCalledTimes(4)
})

it('shows an accessible delay notice, stops after seven attempts and permits manual retry', async () => {
  const mock = vi.fn(async () => new Response(null, { status: 502 }))
  hosted(mock)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionGate>Ready</SessionGate>
    </QueryClientProvider>,
  )
  await act(() => vi.advanceTimersByTimeAsync(5000))
  expect(screen.getByRole('status').textContent).toContain('about a minute')
  await act(() => vi.advanceTimersByTimeAsync(100000))
  expect(mock).toHaveBeenCalledTimes(7)
  expect(screen.getByRole('alert')).toBeTruthy()
  mock.mockResolvedValueOnce(Response.json({ private: false, role: null, csrf: null }))
  await act(async () => {
    screen.getByRole('button', { name: 'Retry' }).click()
    await vi.advanceTimersByTimeAsync(100)
  })
  expect(screen.getByText('Ready')).toBeTruthy()
})

it('cancels a pending retry when navigation makes the request obsolete', async () => {
  const mock = vi.fn(async () => new Response(null, { status: 503 }))
  hosted(mock)
  const controller = new AbortController()
  const pending = expect(getRuns(controller.signal)).rejects.toMatchObject({ name: 'AbortError' })
  await vi.advanceTimersByTimeAsync(500)
  controller.abort()
  await pending
  await vi.advanceTimersByTimeAsync(95000)
  expect(mock).toHaveBeenCalledTimes(1)
})

it('rejects invalid JSON without reflecting the response', async () => {
  hosted(vi.fn().mockResolvedValue(new Response('invalid', {
    headers: { 'Content-Type': 'application/json' },
  })))
  await expect(readSession()).rejects.toThrow('Invalid JSON response')
})

it('never retries writes or a forbidden dashboard response during public startup', async () => {
  const mock = vi.fn().mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(new Response(null, { status: 403 }))
  hosted(mock)
  await expect(submitExperiment({} as Settings, 'example')).rejects.toThrow()
  await expect(getRuns()).rejects.toThrow()
  expect(mock).toHaveBeenCalledTimes(2)
})

it.each(['csv', 'json', 'pdf'] as const)('rejects HTML masquerading as a %s download', async kind => {
  const mock = vi.fn().mockResolvedValueOnce(Response.json([
    { kind, artifact_id: 'a'.repeat(32), size_bytes: 6 },
  ])).mockResolvedValueOnce(new Response('<html>', { headers: { 'Content-Type': 'text/html' } }))
  vi.stubGlobal('fetch', mock)
  await expect(fetchArtifact('b'.repeat(64), kind)).rejects.toThrow('Unexpected report format')
})
