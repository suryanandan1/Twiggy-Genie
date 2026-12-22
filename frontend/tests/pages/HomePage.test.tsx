import { ThemeProvider } from '@mui/material/styles'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it } from 'vitest'

import { routes } from '../../src/routes'
import { theme } from '../../src/theme'
import { jsonResponse, mockFetch } from '../helpers'

const HEALTH = { status: 'ok', service: 'twiggy-genie-backend', version: '0.1.0' }

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  return render(
    <ThemeProvider theme={theme}>
      <RouterProvider router={router} />
    </ThemeProvider>,
  )
}

describe('HomePage', () => {
  it('shows the headline and a ready backend', async () => {
    mockFetch(async (url) =>
      url.endsWith('/health')
        ? jsonResponse(HEALTH)
        : jsonResponse({ status: 'ready', checks: { database: 'ok' } }),
    )

    renderAt('/')

    expect(screen.getByRole('heading', { name: 'Order food by just asking.' })).toBeInTheDocument()
    expect(await screen.findByText('Backend ready')).toBeInTheDocument()
    expect(screen.getByText(/Version 0\.1\.0/)).toBeInTheDocument()
  })

  it('shows the INR high-value limit', () => {
    mockFetch(async () => jsonResponse(HEALTH))
    renderAt('/')
    expect(screen.getByText(/Orders above ₹2,000 need an extra/)).toBeInTheDocument()
  })

  it('reports an unavailable database when /ready answers 503', async () => {
    mockFetch(async (url) =>
      url.endsWith('/health')
        ? jsonResponse(HEALTH)
        : jsonResponse({ status: 'not_ready', checks: { database: 'unavailable' } }, 503),
    )

    renderAt('/')

    expect(await screen.findByText('Database unavailable')).toBeInTheDocument()
  })

  it('reports an offline backend and recovers on "Check again"', async () => {
    let backendUp = false
    const fetchMock = mockFetch(async (url) => {
      if (!backendUp) throw new TypeError('Failed to fetch')
      return url.endsWith('/health')
        ? jsonResponse(HEALTH)
        : jsonResponse({ status: 'ready', checks: { database: 'ok' } })
    })

    renderAt('/')
    expect(await screen.findByText('Backend offline')).toBeInTheDocument()
    const callsBeforeRecheck = fetchMock.mock.calls.length

    backendUp = true
    await userEvent.click(screen.getByRole('button', { name: /Check again/ }))

    expect(await screen.findByText('Backend ready')).toBeInTheDocument()
    expect(fetchMock.mock.calls.length).toBeGreaterThan(callsBeforeRecheck)
  })
})

describe('routing', () => {
  it('shows a not-found page with a link home for unknown URLs', async () => {
    mockFetch(async () => jsonResponse(HEALTH))

    renderAt('/does-not-exist')

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  })
})
