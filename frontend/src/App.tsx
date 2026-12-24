import CssBaseline from '@mui/material/CssBaseline'
import { ThemeProvider } from '@mui/material/styles'
import { createBrowserRouter, RouterProvider } from 'react-router'

import { routes } from './routes'
import { theme } from './theme'

const router = createBrowserRouter(routes)

export default function App() {
  return (
    <ThemeProvider theme={theme} defaultMode="system">
      {/* CssBaseline: consistent, browser-independent base styles. */}
      <CssBaseline enableColorScheme />
      <RouterProvider router={router} />
    </ThemeProvider>
  )
}
