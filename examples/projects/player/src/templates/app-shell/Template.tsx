import type { ReactNode } from 'react'

export default function AppShell({ slots }: { slots: Record<string, ReactNode> }) {
  return (
    <div className="shell">
      <header className="shell-head">
        <a href="/">▶ Player</a>
      </header>
      <main className="shell-main">{slots.main}</main>
      <aside className="shell-side">{slots.side}</aside>
    </div>
  )
}
