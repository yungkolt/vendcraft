/** Typed client for the Vendcraft API. Paths are relative; Vite proxies them in dev. */

export type ComponentStatus = 'ok' | 'degraded' | 'down' | 'unknown'

export interface HealthComponent {
  status: ComponentStatus
  detail: string | null
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  version: string
  environment: string
  time: string
  components: Record<string, HealthComponent>
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface Job {
  id: string
  kind: string
  status: JobStatus
  attempts: number
  result: Record<string, unknown> | null
  last_error: string | null
  created_at: string
  updated_at: string
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    throw new ApiError(response.status, `${init?.method ?? 'GET'} ${path} → ${response.status}`)
  }
  return (await response.json()) as T
}

export const api = {
  health: () => request<HealthResponse>('/healthz'),
  sendPing: () => request<Job>('/api/v1/diagnostics/ping', { method: 'POST' }),
  getJob: (id: string) => request<Job>(`/api/v1/diagnostics/jobs/${encodeURIComponent(id)}`),
}
