import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { AppShell } from './shell/AppShell'
import './shell/shell.css'

const root = document.getElementById('root')
if (!root) throw new Error('Missing #root element')

createRoot(root).render(
  <StrictMode>
    <AppShell />
  </StrictMode>,
)
