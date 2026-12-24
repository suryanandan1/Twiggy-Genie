import { Navigate, Outlet, useLocation } from 'react-router'

import { useAuth } from '../context/auth'

/**
 * Wraps the pages that need a login. This is for convenience, not security:
 * the backend checks the token on every request.
 */
export default function RequireAuth() {
  const { user } = useAuth()
  const location = useLocation()
  return user ? <Outlet /> : <Navigate to="/login" replace state={{ from: location }} />
}
