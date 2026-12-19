import type { ReactNode } from 'react'
import { WorkspaceShell } from '../WorkspaceShell'

export default function WorkspaceLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <WorkspaceShell />
      {children}
    </>
  )
}
