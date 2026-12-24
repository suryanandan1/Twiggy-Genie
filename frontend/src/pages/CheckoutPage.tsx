import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Link from '@mui/material/Link'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useCallback, useState } from 'react'
import { Link as RouterLink, useNavigate } from 'react-router'

import { confirmHighValue, placeOrder, previewOrder } from '../api/orders'
import EmptyState from '../components/EmptyState'
import PageHeader from '../components/PageHeader'
import VegMark from '../components/VegMark'
import { useCart } from '../context/cart'
import Totals from '../features/cart/Totals'
import { allergenText } from '../features/catalog/text'
import Countdown from '../features/orders/Countdown'
import SecondApproval from '../features/orders/SecondApproval'
import { useResource } from '../hooks/useResource'
import { useSubmit } from '../hooks/useSubmit'
import type { CartItem } from '../types/cart'
import type { OrderPreview } from '../types/order'
import { budgetReason } from '../utils/budget'
import { errorCode, errorMessage } from '../utils/errors'
import { formatInr, formatIstTime } from '../utils/format'
import { singleFlight } from '../utils/singleFlight'

/**
 * Preview, approve, order. The server makes the preview and checks every rule
 * again when the order is placed; this page only shows it and asks.
 */
export default function CheckoutPage() {
  // Each preview replaces the one before it, so ask for exactly one per round.
  const [round, setRound] = useState(1)
  const [request] = useState(() => singleFlight(previewOrder))
  const key = `preview:${round}`
  const { data: preview, error } = useResource(key, () => request(key))
  const newPreview = () => setRound(round + 1)

  return (
    <Box sx={{ maxWidth: 720, mx: 'auto' }}>
      <PageHeader title="Review your order">
        Nothing is ordered until you press the button at the end. This is a simulation: no payment
        is taken.
      </PageHeader>
      {preview ? (
        <Review key={preview.confirmation_id} preview={preview} onNewPreview={newPreview} />
      ) : null}
      {error ? <NoPreview error={error} onRetry={newPreview} /> : null}
      {!preview && !error ? <Skeleton variant="rounded" height={420} /> : null}
    </Box>
  )
}

function NoPreview({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  if (errorCode(error) === 'cart_empty') {
    return (
      <EmptyState
        title="Your cart is empty"
        action={
          <Button variant="contained" component={RouterLink} to="/restaurants">
            Browse restaurants
          </Button>
        }
      >
        Add a dish first, then come back here.
      </EmptyState>
    )
  }
  return (
    <EmptyState
      title="This cannot be ordered yet"
      action={
        <Stack direction="row" spacing={1}>
          <Button variant="contained" component={RouterLink} to="/cart">
            Back to the cart
          </Button>
          <Button onClick={onRetry}>Try again</Button>
        </Stack>
      }
    >
      {budgetReason(errorMessage(error))}
    </EmptyState>
  )
}

interface ReviewProps {
  preview: OrderPreview
  onNewPreview: () => void
}

function Review({ preview, onNewPreview }: ReviewProps) {
  const { cart, delivery_address: address, requires_high_value_confirmation: high } = preview
  const { total } = cart.pricing
  const { refresh } = useCart()
  const navigate = useNavigate()
  const [secondStep, setSecondStep] = useState(false)
  const [expired, setExpired] = useState(false)
  const onExpired = useCallback(() => setExpired(true), [])
  // One key for every attempt with this preview: if an answer gets lost, trying
  // again returns the same order instead of placing a second one.
  const [orderKey] = useState(() => crypto.randomUUID())

  const { busy, error, submit } = useSubmit(async () => {
    if (high) await confirmHighValue(preview.confirmation_id, total)
    const order = await placeOrder(preview.confirmation_id, orderKey)
    void refresh() // the cart is empty now
    await navigate(`/orders/${order.reference}`, { replace: true })
  })
  const unanswered = ['network_error', 'timeout'].includes(errorCode(error) ?? '')
  const refused = Boolean(error) && !unanswered

  return (
    <Stack spacing={3}>
      <Box
        component="section"
        aria-label="Order preview"
        sx={{
          p: { xs: 2, sm: 3 },
          borderRadius: 3,
          border: 1,
          borderColor: 'divider',
          bgcolor: 'background.paper',
        }}
      >
        <Typography variant="h3" component="h2">
          {cart.restaurant?.name}
        </Typography>
        <Box component="ul" sx={{ listStyle: 'none', p: 0, my: 2 }}>
          {cart.items.map((item) => (
            <PreviewLine key={item.id} item={item} />
          ))}
        </Box>
        <Totals pricing={cart.pricing} />
        <Box sx={{ mt: 2.5 }}>
          <Typography sx={{ fontWeight: 640 }}>Deliver to</Typography>
          <Typography>
            {address.text}{' '}
            <Link component={RouterLink} to="/profile/address">
              Change
            </Link>
          </Typography>
          {cart.eta ? (
            <Typography color="textSecondary">
              About {cart.eta.eta_minutes} min, around{' '}
              {formatIstTime(cart.eta.estimated_delivery_at)}
            </Typography>
          ) : null}
        </Box>
      </Box>

      {unanswered ? (
        <Alert severity="warning">
          We got no answer from the server, so we do not know if your order was placed. Trying again
          is safe: it can never be placed twice.
        </Alert>
      ) : null}
      {refused || (expired && !unanswered && !busy) ? (
        <Alert
          severity={refused ? 'error' : 'info'}
          action={
            <Button color="inherit" onClick={onNewPreview}>
              Check the order again
            </Button>
          }
        >
          {refused
            ? budgetReason(errorMessage(error))
            : 'This preview has expired. Prices and times may have changed.'}
        </Alert>
      ) : (
        <Box>
          {high && secondStep ? (
            <Box component="section" aria-label="Second approval">
              <Typography variant="h3" component="h2">
                Confirm the amount once more
              </Typography>
              <Typography color="textSecondary" sx={{ mt: 0.5, mb: 1.5 }}>
                Orders above {formatInr(preview.high_value_threshold)} need a second approval.
              </Typography>
              <SecondApproval total={total} busy={busy} onConfirm={() => void submit()} />
            </Box>
          ) : (
            <Button
              size="large"
              variant="contained"
              color="secondary"
              loading={busy}
              onClick={() => (high ? setSecondStep(true) : void submit())}
            >
              {high ? 'Confirm, step 1 of 2' : `Place order for ${formatInr(total)}`}
            </Button>
          )}
          <Typography variant="body2" color="textSecondary" sx={{ mt: 1.5 }}>
            This preview is valid for{' '}
            <Countdown seconds={preview.expires_in_seconds} onEnd={onExpired} />.
          </Typography>
        </Box>
      )}
      <Link component={RouterLink} to="/cart" sx={{ alignSelf: 'flex-start' }}>
        Back to the cart
      </Link>
    </Stack>
  )
}

function PreviewLine({ item }: { item: CartItem }) {
  return (
    <Box
      component="li"
      sx={{
        display: 'grid',
        gridTemplateColumns: 'auto minmax(0, 1fr) auto',
        columnGap: 1.25,
        py: 1,
        borderBottom: 1,
        borderColor: 'divider',
      }}
    >
      <Box sx={{ pt: 0.375 }}>
        <VegMark type={item.veg_type} />
      </Box>
      <div>
        <Typography>
          {item.quantity} × {item.name}
        </Typography>
        <Typography variant="body2" color="textSecondary">
          {formatInr(item.unit_price)} each · {allergenText(item.allergens)}
        </Typography>
      </div>
      <Typography className="numbers">{formatInr(item.line_total)}</Typography>
    </Box>
  )
}
