import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import LinearProgress from '@mui/material/LinearProgress'
import Link from '@mui/material/Link'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'
import { Link as RouterLink } from 'react-router'

import ErrorState from '../../components/ErrorState'
import { useCart } from '../../context/cart'
import type { Cart, CartItem } from '../../types/cart'
import { formatInr, formatIstTime } from '../../utils/format'
import CartIssues from './CartIssues'
import CartLine from './CartLine'
import Totals from './Totals'

interface CartPanelProps {
  title?: string
  /** What to show when nothing is in the cart. */
  empty: ReactNode
  onReplace?: (item: CartItem) => void
}

/**
 * The live cart: on the cart page, next to a menu and next to the chat. All of
 * them show the same cart from the cart context, so they always agree.
 */
export default function CartPanel({ title = 'Your cart', empty, onReplace }: CartPanelProps) {
  const { cart, error, busy, refresh } = useCart()
  return (
    <Box
      component="section"
      aria-label={title}
      aria-busy={busy}
      sx={{
        position: 'relative',
        overflow: 'hidden',
        p: 2.5,
        borderRadius: 3,
        border: 1,
        borderColor: 'divider',
        bgcolor: 'background.paper',
      }}
    >
      {busy ? (
        <LinearProgress
          aria-label="Saving your cart"
          sx={{ position: 'absolute', top: 0, left: 0, right: 0 }}
        />
      ) : null}
      <Typography variant="h3" component="h2">
        {title}
      </Typography>
      {!cart && error ? (
        <Box sx={{ mt: 2 }}>
          <ErrorState error={error} onRetry={() => void refresh()} />
        </Box>
      ) : null}
      {!cart && !error ? (
        <Box aria-hidden="true" sx={{ mt: 1 }}>
          <Skeleton height={48} />
          <Skeleton height={48} />
          <Skeleton width="60%" />
        </Box>
      ) : null}
      {cart && cart.items.length === 0 ? <Box sx={{ mt: 1 }}>{empty}</Box> : null}
      {cart && cart.items.length > 0 ? <FilledCart cart={cart} onReplace={onReplace} /> : null}
    </Box>
  )
}

function FilledCart({ cart, onReplace }: { cart: Cart; onReplace?: (item: CartItem) => void }) {
  const { busy } = useCart()
  return (
    <>
      {cart.restaurant ? (
        <Typography variant="body2" color="textSecondary">
          From{' '}
          <Link component={RouterLink} to={`/restaurants/${cart.restaurant.id}`}>
            {cart.restaurant.name}
          </Link>
          {cart.eta
            ? ` · ${cart.eta.eta_minutes} min, about ${formatIstTime(cart.eta.estimated_delivery_at)}`
            : ''}
        </Typography>
      ) : null}
      <Box component="ul" sx={{ listStyle: 'none', p: 0, m: 0, my: 1 }}>
        {cart.items.map((item) => (
          <CartLine
            key={item.id}
            item={item}
            issues={cart.issues.filter((issue) => issue.item_id === item.id)}
            onReplace={onReplace}
          />
        ))}
      </Box>
      <Stack spacing={2} sx={{ mt: 2 }}>
        <Totals pricing={cart.pricing} />
        <BudgetLine cart={cart} />
        <CartIssues cart={cart} />
        {cart.requires_high_value_confirmation ? (
          <Typography variant="body2" color="textSecondary">
            Orders above ₹2,000 are confirmed twice.
          </Typography>
        ) : null}
        <Button
          size="large"
          variant="contained"
          color="secondary"
          component={RouterLink}
          to="/checkout"
          disabled={busy || !cart.ready_for_checkout}
        >
          Review order
        </Button>
      </Stack>
    </>
  )
}

function BudgetLine({ cart }: { cart: Cart }) {
  const { busy, revokeBudget } = useCart()
  const { limit, source, remaining, authorization_expires_at: until } = cart.budget
  if (limit === null) return null
  if (source === 'order_budget_authorization') {
    return (
      <Box>
        <Typography variant="body2" color="textSecondary">
          You allowed up to {formatInr(limit)} for this order
          {until ? `, until ${formatIstTime(until)}` : ''}.
        </Typography>
        <Button size="small" disabled={busy} onClick={() => void revokeBudget()} sx={{ ml: -0.5 }}>
          Use my usual budget
        </Button>
      </Box>
    )
  }
  return (
    <Typography variant="body2" color="textSecondary">
      Budget {formatInr(limit)}
      {remaining !== null && remaining >= 0 ? `, ${formatInr(remaining)} left` : ''}
    </Typography>
  )
}
