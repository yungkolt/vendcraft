import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { NavItem } from '@/components/layout/nav'

export function ComingSoon({ item }: { item: NavItem }) {
  const Icon = item.icon
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">{item.label}</h1>
      <Card>
        <CardHeader className="flex-row items-center gap-3">
          <Icon className="text-muted-foreground size-5" aria-hidden />
          <CardTitle>Not built yet</CardTitle>
          <Badge className="ml-auto">{item.phase}</Badge>
        </CardHeader>
        <CardContent>
          <CardDescription>{item.summary}</CardDescription>
        </CardContent>
      </Card>
    </div>
  )
}
