import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type { HealthResponse, Job } from './lib/api'

const healthy: HealthResponse = {
  status: 'ok',
  version: '0.1.0',
  environment: 'local',
  time: '2026-11-30T00:00:00Z',
  components: {
    api: { status: 'ok', detail: null },
    database: { status: 'ok', detail: null },
    worker: { status: 'ok', detail: 'worker-1 v0.1.0, last seen 2s ago' },
  },
}

const job = (status: Job['status'], result: Job['result'] = null): Job => ({
  id: 'abcdef12-0000-0000-0000-000000000000',
  kind: 'diagnostics.ping',
  status,
  attempts: status === 'queued' ? 0 : 1,
  result,
  last_error: null,
  created_at: '2026-11-30T00:00:00Z',
  updated_at: '2026-11-30T00:00:00Z',
})

function mockFetch(routes: Record<string, () => unknown>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const handler = Object.entries(routes).find(([prefix]) => url.startsWith(prefix))?.[1]
    if (!handler) return new Response('not found', { status: 404 })
    return new Response(JSON.stringify(handler()), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
}

function renderApp(path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Overview', () => {
  it('shows each component as healthy', async () => {
    mockFetch({ '/healthz': () => healthy })
    renderApp()
    const status = screen.getByRole('region', { name: 'System status' })
    expect(await within(status).findAllByText('Healthy')).toHaveLength(3)
    expect(within(status).getByText(/worker-1 v0.1.0/)).toBeInTheDocument()
  })

  it('marks the API down when /healthz is unreachable', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('network'))
    renderApp()
    expect(await screen.findByText('cannot reach the API')).toBeInTheDocument()
  })

  it('round-trips a test job and lists tool versions', async () => {
    mockFetch({
      '/healthz': () => healthy,
      '/api/v1/diagnostics/ping': () => job('queued'),
      '/api/v1/diagnostics/jobs/': () =>
        job('succeeded', {
          pong: true,
          tools: { terraform: '1.17.2', pwsh: '7.7.0', pester: '5.9.1', maester: null },
        }),
    })
    renderApp()
    await userEvent.click(screen.getByRole('button', { name: /send test job/i }))
    expect(await screen.findByText('1.17.2')).toBeInTheDocument()
    expect(screen.getByText('succeeded')).toBeInTheDocument()
    expect(screen.getByText('not installed')).toBeInTheDocument()
  })
})

describe('Navigation', () => {
  it('shows what a future page will do', async () => {
    mockFetch({ '/healthz': () => healthy })
    renderApp('/findings')
    expect(screen.getByRole('heading', { name: 'Findings' })).toBeInTheDocument()
    expect(screen.getByText('Phase 4')).toBeInTheDocument()
  })
})
