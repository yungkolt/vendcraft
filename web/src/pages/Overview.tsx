import { useMutation, useQuery } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, CircleHelp, CircleX, LoaderCircle, Send } from 'lucide-react'
import { useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api, type ComponentStatus, type HealthComponent, type Job } from '@/lib/api'

const STATUS_UI: Record<
  ComponentStatus,
  { tone: 'ok' | 'warn' | 'bad' | 'neutral'; label: string; Icon: typeof CircleCheck }
> = {
  ok: { tone: 'ok', label: 'Healthy', Icon: CircleCheck },
  degraded: { tone: 'warn', label: 'Degraded', Icon: CircleAlert },
  down: { tone: 'bad', label: 'Down', Icon: CircleX },
  unknown: { tone: 'neutral', label: 'Unknown', Icon: CircleHelp },
}

const COMPONENTS: { key: string; title: string; description: string }[] = [
  { key: 'api', title: 'API', description: 'FastAPI service' },
  { key: 'database', title: 'Database', description: 'PostgreSQL 16' },
  { key: 'worker', title: 'Worker', description: 'Job runner: Terraform, PowerShell, Maester' },
]

function StatusCard({
  title,
  description,
  component,
}: {
  title: string
  description: string
  component: HealthComponent
}) {
  const { tone, label, Icon } = STATUS_UI[component.status]
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between">
        <div className="space-y-1">
          <CardTitle>{title}</CardTitle>
          <CardDescription>{description}</CardDescription>
        </div>
        <Badge tone={tone}>
          <Icon className="size-3.5" aria-hidden />
          {label}
        </Badge>
      </CardHeader>
      {component.detail && (
        <CardContent className="text-muted-foreground text-xs">{component.detail}</CardContent>
      )}
    </Card>
  )
}

function SystemStatus() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 5000 })

  if (health.isError) {
    return (
      <div className="grid gap-4 md:grid-cols-3">
        {COMPONENTS.map((c) => (
          <StatusCard
            key={c.key}
            title={c.title}
            description={c.description}
            component={{
              status: c.key === 'api' ? 'down' : 'unknown',
              detail: c.key === 'api' ? 'cannot reach the API' : null,
            }}
          />
        ))}
      </div>
    )
  }

  return (
    <div className="grid gap-4 md:grid-cols-3">
      {COMPONENTS.map((c) => (
        <StatusCard
          key={c.key}
          title={c.title}
          description={c.description}
          component={health.data?.components[c.key] ?? { status: 'unknown', detail: 'checking…' }}
        />
      ))}
    </div>
  )
}

const isFinished = (job: Job | undefined) => job?.status === 'succeeded' || job?.status === 'failed'

function TestJob() {
  const [jobId, setJobId] = useState<string | null>(null)
  const send = useMutation({ mutationFn: api.sendPing, onSuccess: (job) => setJobId(job.id) })
  const job = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.getJob(jobId ?? ''),
    enabled: jobId !== null,
    refetchInterval: (query) => (isFinished(query.state.data) ? false : 1000),
  })

  const running = send.isPending || (jobId !== null && !isFinished(job.data))
  const tools = (job.data?.result?.tools ?? null) as Record<string, string | null> | null

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="space-y-1">
          <CardTitle>Queue round trip</CardTitle>
          <CardDescription>
            Sends a ping job through Postgres to the worker and shows the tool versions it reports.
          </CardDescription>
        </div>
        <Button variant="outline" size="sm" onClick={() => send.mutate()} disabled={running}>
          {running ? <LoaderCircle className="animate-spin" /> : <Send />}
          Send test job
        </Button>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {send.isError && (
          <p className="text-bad">
            Couldn’t enqueue the job. Diagnostics only work with VENDCRAFT_ENV=local.
          </p>
        )}
        {job.data && (
          <p>
            Job <code className="text-xs">{job.data.id.slice(0, 8)}</code> is{' '}
            <span className="font-medium">{job.data.status}</span>
            {job.data.last_error && <span className="text-bad"> — {job.data.last_error}</span>}
          </p>
        )}
        {tools && (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
            {Object.entries(tools).map(([name, version]) => (
              <div key={name}>
                <dt className="text-muted-foreground text-xs capitalize">{name}</dt>
                <dd className="font-mono text-xs">{version ?? 'not installed'}</dd>
              </div>
            ))}
          </dl>
        )}
      </CardContent>
    </Card>
  )
}

export function Overview() {
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
        <p className="text-muted-foreground text-sm">
          Scan tenants, recommend fixes, and let operators and agents change them safely.
        </p>
      </div>
      <section aria-label="System status" className="space-y-3">
        <h2 className="text-muted-foreground text-sm font-medium">System status</h2>
        <SystemStatus />
      </section>
      <TestJob />
    </div>
  )
}
