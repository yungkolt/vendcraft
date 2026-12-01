import {
  Building2,
  LayoutDashboard,
  Package,
  Settings,
  ShieldAlert,
  Stamp,
  Store,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  /** What the page will do, and the build phase that delivers it. */
  summary: string
  phase: string
}

export const NAV_ITEMS: NavItem[] = [
  {
    to: '/',
    label: 'Overview',
    icon: LayoutDashboard,
    summary: 'System health, findings by severity, pending approvals and recent receipts.',
    phase: 'Phase 1',
  },
  {
    to: '/tenants',
    label: 'Tenants',
    icon: Building2,
    summary: 'Onboard tenants with admin consent (Reader or Operator) and see their baseline.',
    phase: 'Phase 3',
  },
  {
    to: '/findings',
    label: 'Findings',
    icon: ShieldAlert,
    summary:
      'Normalized results from Maester, ScubaGear, Azure Policy and Resource Graph, each with a recommendation and a fix.',
    phase: 'Phase 4',
  },
  {
    to: '/orders',
    label: 'Orders',
    icon: Package,
    summary:
      'Every change from an operator or agent: plan, policy gate, cost, approval, apply, validation and receipt.',
    phase: 'Phase 6',
  },
  {
    to: '/approvals',
    label: 'Approvals',
    icon: Stamp,
    summary:
      'Changes waiting for a human, with the plan explained and who (or which agent) asked for it.',
    phase: 'Phase 8',
  },
  {
    to: '/catalog',
    label: 'Catalog',
    icon: Store,
    summary:
      'Approved products: Azure landing zones and Entra baselines that fixes and agents can order.',
    phase: 'Phase 5',
  },
  {
    to: '/settings',
    label: 'Settings',
    icon: Settings,
    summary: 'Baselines, policy, agent access and notification settings.',
    phase: 'Phase 8',
  },
]
