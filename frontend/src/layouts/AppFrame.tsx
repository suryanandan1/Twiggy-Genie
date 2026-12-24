import AuthProvider from '../context/AuthProvider'
import { useAuth } from '../context/auth'
import CartProvider from '../context/CartProvider'
import GenieProvider from '../context/GenieProvider'
import NotificationProvider from '../context/NotificationProvider'
import ProfileProvider from '../context/ProfileProvider'
import RootLayout from './RootLayout'

/** The shared state, from the outside in, and then the frame that shows the pages. */
export default function AppFrame() {
  return (
    <AuthProvider>
      <NotificationProvider>
        <UserState />
      </NotificationProvider>
    </AuthProvider>
  )
}

/**
 * Everything that belongs to one user. The key makes React throw all of it
 * away when the user changes, so nobody ever sees the previous user's cart.
 */
function UserState() {
  const { user } = useAuth()
  return (
    <ProfileProvider key={user?.id ?? 'visitor'}>
      <CartProvider>
        <GenieProvider>
          <RootLayout />
        </GenieProvider>
      </CartProvider>
    </ProfileProvider>
  )
}
