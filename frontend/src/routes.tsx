import type { RouteObject } from 'react-router'

import RootLayout from './layouts/RootLayout'
import ErrorPage from './pages/ErrorPage'
import HomePage from './pages/HomePage'

/** All app routes. Shared by the real router (App.tsx) and the tests. */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <RootLayout />,
    errorElement: <ErrorPage />,
    children: [{ index: true, element: <HomePage /> }],
  },
]
