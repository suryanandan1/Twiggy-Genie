import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useEffect } from 'react'
import { Link as RouterLink, useParams } from 'react-router'

import { fetchOrder } from '../api/orders'
import EmptyState from '../components/EmptyState'
import ErrorState from '../components/ErrorState'
import PageHeader from '../components/PageHeader'
import VegMark from '../components/VegMark'
import Totals from '../features/cart/Totals'
import CancelOrder from '../features/orders/CancelOrder'
import Timeline from '../features/orders/Timeline'
import { useResource } from '../hooks/useResource'
import type { Order } from '../types/order'
import { errorCode } from '../utils/errors'
import { formatInr, formatIstDateTime, formatIstTime } from '../utils/format'

const REFRESH_MS = 10_000

export default function OrderPage() {
  const { reference = '' } = useParams()
  const { data, error, reload } = useResource(`order:${reference}`, (signal) =>
    fetchOrder(reference, signal),
  )

  // Live tracking: ask again until the order is delivered or cancelled.
  const moving = data !== undefined && !data.is_terminal
  useEffect(() => {
    if (!moving) return
    const timer = setInterval(reload, REFRESH_MS)
    return () => clearInterval(timer)
  }, [moving, reload])

  if (!data) {
    if (errorCode(error) === 'order_not_found') {
      return (
        <EmptyState
          isPage
          title="You have no such order"
          action={
            <Button variant="contained" component={RouterLink} to="/orders">
              See my orders
            </Button>
          }
        >
          Check the reference, for example TG-1A2B3C4D.
        </EmptyState>
      )
    }
    return error ? (
      <ErrorState error={error} onRetry={reload} />
    ) : (
      <Skeleton variant="rounded" height={420} />
    )
  }
  return (
    <Box sx={{ maxWidth: 960, mx: 'auto' }}>
      <PageHeader title={`Order ${data.reference}`}>
        {data.restaurant.name}, placed {formatIstDateTime(data.placed_at)}
      </PageHeader>
      {error ? (
        <Box sx={{ mb: 2 }}>
          <ErrorState error={error} onRetry={reload} />
        </Box>
      ) : null}
      <Box
        sx={{
          display: 'grid',
          gap: 4,
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '1fr 1fr' },
          alignItems: 'start',
        }}
      >
        <Stack spacing={3}>
          <Typography variant="h3" component="p" role="status">
            {headline(data)}
          </Typography>
          <Timeline order={data} />
          {data.can_cancel ? (
            <Stack spacing={1} sx={{ alignItems: 'flex-start' }}>
              <CancelOrder order={data} onDone={reload} />
            </Stack>
          ) : null}
        </Stack>
        <Receipt order={data} />
      </Box>
    </Box>
  )
}

function headline(order: Order): string {
  if (order.status === 'delivered') {
    return `Delivered at ${formatIstTime(order.delivered_at ?? order.evaluated_at)}`
  }
  if (order.status === 'cancelled') {
    return order.cancellation_reason ? `Cancelled: ${order.cancellation_reason}` : 'Cancelled'
  }
  // Both times are the server's, so a wrong clock on this device does not matter.
  const left = Date.parse(order.delivery.estimated_delivery_at) - Date.parse(order.evaluated_at)
  return `Arriving in about ${Math.max(1, Math.round(left / 60_000))} min`
}

function Receipt({ order }: { order: Order }) {
  return (
    <Box
      component="section"
      aria-label="Receipt"
      sx={{
        p: 2.5,
        borderRadius: 3,
        border: 1,
        borderColor: 'divider',
        bgcolor: 'background.paper',
      }}
    >
      <Box component="ul" sx={{ listStyle: 'none', p: 0, m: 0, mb: 2 }}>
        {order.items.map((item) => (
          <Stack
            component="li"
            key={item.line_number}
            direction="row"
            spacing={1}
            sx={{ alignItems: 'center', py: 0.5 }}
          >
            <VegMark type={item.veg_type} />
            <Box component="span" sx={{ flexGrow: 1 }}>
              {item.quantity} × {item.name}
            </Box>
            <span className="numbers">{formatInr(item.line_total)}</span>
          </Stack>
        ))}
      </Box>
      <Totals pricing={order.pricing} />
      <Typography sx={{ fontWeight: 640, mt: 2.5 }}>Deliver to</Typography>
      <Typography color="textSecondary">{order.delivery.address_text}</Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mt: 2 }}>
        Simulated order: no payment was taken and no food is really on its way.
      </Typography>
    </Box>
  )
}
