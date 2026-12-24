import type { ComponentType } from 'react'
import type { RouteObject } from 'react-router'

import RequireAuth from './components/RequireAuth'
import AppFrame from './layouts/AppFrame'
import ErrorPage from './pages/ErrorPage'
import HomePage from './pages/HomePage'

/** Download a page's code only when somebody opens it. */
function lazy(load: () => Promise<{ default: ComponentType }>) {
  return async () => ({ Component: (await load()).default })
}

/** All app routes. Shared by the real router (App.tsx) and the tests. */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppFrame />,
    errorElement: <ErrorPage failed />,
    // Shown while the code of the first page is still loading.
    hydrateFallbackElement: <></>,
    children: [
      { index: true, element: <HomePage /> },
      { path: 'login', lazy: lazy(() => import('./pages/LoginPage')) },
      { path: 'register', lazy: lazy(() => import('./pages/RegisterPage')) },
      { path: 'restaurants', lazy: lazy(() => import('./pages/DiscoverPage')) },
      { path: 'restaurants/:restaurantId', lazy: lazy(() => import('./pages/RestaurantPage')) },
      {
        element: <RequireAuth />,
        children: [
          { path: 'profile', lazy: lazy(() => import('./pages/ProfilePage')) },
          { path: 'profile/address', lazy: lazy(() => import('./pages/AddressPage')) },
          { path: 'cart', lazy: lazy(() => import('./pages/CartPage')) },
          { path: 'checkout', lazy: lazy(() => import('./pages/CheckoutPage')) },
          { path: 'orders', lazy: lazy(() => import('./pages/OrdersPage')) },
          { path: 'orders/:reference', lazy: lazy(() => import('./pages/OrderPage')) },
          { path: 'genie/:conversationId?', lazy: lazy(() => import('./pages/GeniePage')) },
        ],
      },
      { path: '*', element: <ErrorPage /> },
    ],
  },
]
