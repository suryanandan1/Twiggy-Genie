import { ThemeProvider } from '@mui/material/styles'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { onTestFinished } from 'vitest'

import { endSession, startSession } from '../src/api/session'
import { routes } from '../src/routes'
import { theme } from '../src/theme'
import { account, makeCart, makeProfile } from './fixtures'

/** What the app asks for on almost every page of a logged-in user. */
export const BASICS = {
  'GET /api/profile': makeProfile(),
  'GET /api/cart': makeCart(0),
}

/** The real app, with all its routes and shared state, at this address. */
export function renderApp(path: string, { visitor = false } = {}) {
  if (!visitor) {
    startSession({ access_token: 'token-1', token_type: 'bearer', expires_in: 3600, user: account })
  }
  onTestFinished(() => {
    endSession('logged_out')
    localStorage.clear()
  })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <ThemeProvider theme={theme}>
      <RouterProvider router={router} />
    </ThemeProvider>,
  )
  return {
    user: userEvent.setup(),
    /** The address the user is at now. */
    path: () => router.state.location.pathname + router.state.location.search,
  }
}
