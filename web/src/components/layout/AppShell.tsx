import { Moon, Sun } from 'lucide-react'
import { useEffect } from 'react'
import { NavLink, Outlet } from 'react-router'
import { Button } from '@/components/ui/button'
import { applyTheme, useTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { NAV_ITEMS } from './nav'

export function AppShell() {
  const { theme, toggle } = useTheme()
  useEffect(() => applyTheme(theme), [theme])

  return (
    <div className="flex min-h-screen">
      <aside className="bg-card flex w-60 shrink-0 flex-col border-r">
        <div className="flex h-14 items-center gap-2.5 border-b px-4">
          <img src="/logo.svg" alt="" className="pixelated size-7" />
          <span className="font-semibold tracking-tight">Vendcraft</span>
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5 p-2">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                cn(
                  'text-muted-foreground hover:bg-accent hover:text-accent-foreground flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors',
                  isActive && 'bg-accent text-accent-foreground font-medium',
                )
              }
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="text-muted-foreground border-t p-3 text-xs">
          Guardrails for agents and operators changing Azure &amp; Entra.
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-end border-b px-6">
          <Button
            variant="ghost"
            size="icon"
            onClick={toggle}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            {theme === 'dark' ? <Sun /> : <Moon />}
          </Button>
        </header>
        <main className="flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
