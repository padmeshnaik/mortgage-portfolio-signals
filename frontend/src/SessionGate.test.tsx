// @vitest-environment jsdom
import { afterEach, it, expect, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SessionGate } from './SessionGate'
import type { Settings } from './api'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.resetModules()
})

it('keeps content hidden on a failed access check and supports keyboard retry', async () => {
  const user = userEvent.setup()
  vi.stubGlobal(
    'fetch',
    vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(Response.json({ private: false, role: null, csrf: null })),
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionGate>Dashboard content</SessionGate>
    </QueryClientProvider>,
  )
  await screen.findByRole('alert')
  expect(screen.queryByText('Dashboard content')).toBeNull()
  await user.tab()
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Retry' }))
  await user.keyboard('{Enter}')
  expect(await screen.findByText('Dashboard content')).toBeTruthy()
})

it('shows sign in without rendering private content until authenticated', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => Response.json({ private: true, role: null, csrf: null })),
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionGate>Private results</SessionGate>
    </QueryClientProvider>,
  )
  expect((await screen.findByRole('link', { name: 'Sign in' })).getAttribute('href')).toBe(
    '/api/auth/login',
  )
  expect(screen.queryByText('Private results')).toBeNull()
})

it('attaches the session CSRF token to writes and resolves preset exports with GET', async () => {
  const api = await import('./api')
  const mock = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ private: true, role: 'analyst', csrf: 'synthetic' }))
    .mockResolvedValueOnce(new Response(null, { status: 403 }))
    .mockResolvedValueOnce(Response.json([]))
  vi.stubGlobal('fetch', mock)
  await api.readSession()
  await expect(api.submitExperiment({} as Settings, 'key')).rejects.toThrow()
  expect(mock.mock.calls[1][1].headers['X-CSRF-Token']).toBe('synthetic')
  await expect(api.fetchArtifact('a'.repeat(64), 'pdf')).rejects.toThrow()
  expect(mock.mock.calls[2][1].method).toBe('GET')
  expect(mock.mock.calls[2][1].headers['X-CSRF-Token']).toBeUndefined()
})
