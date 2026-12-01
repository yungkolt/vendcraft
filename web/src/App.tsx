import { Route, Routes } from 'react-router'
import { AppShell } from '@/components/layout/AppShell'
import { NAV_ITEMS } from '@/components/layout/nav'
import { ComingSoon } from '@/pages/ComingSoon'
import { Overview } from '@/pages/Overview'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Overview />} />
        {NAV_ITEMS.filter((item) => item.to !== '/').map((item) => (
          <Route key={item.to} path={item.to.slice(1)} element={<ComingSoon item={item} />} />
        ))}
        <Route
          path="*"
          element={<p className="text-muted-foreground text-sm">Page not found.</p>}
        />
      </Route>
    </Routes>
  )
}
