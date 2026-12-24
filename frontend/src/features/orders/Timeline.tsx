import CheckIcon from '@mui/icons-material/Check'
import CloseIcon from '@mui/icons-material/Close'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'

import type { Order, OrderStatus } from '../../types/order'
import { formatIstTime } from '../../utils/format'

/** Every order goes through these, in this order, unless it is cancelled. */
const STEPS: { status: OrderStatus; label: string }[] = [
  { status: 'placed', label: 'Order placed' },
  { status: 'accepted', label: 'Accepted by the restaurant' },
  { status: 'preparing', label: 'Being prepared' },
  { status: 'out_for_delivery', label: 'Out for delivery' },
  { status: 'delivered', label: 'Delivered' },
]

/** The order's journey. What happened comes from the server's own record. */
export default function Timeline({ order }: { order: Order }) {
  // A cancelled order shows only what really happened.
  const steps = order.status === 'cancelled' ? order.timeline : STEPS
  return (
    <Box component="ol" aria-label="Order progress" sx={{ listStyle: 'none', p: 0, m: 0 }}>
      {steps.map(({ status, label }) => {
        const event = order.timeline.find((entry) => entry.status === status)
        const current = order.status === status
        const cancelled = status === 'cancelled'
        return (
          <Box
            component="li"
            key={status}
            aria-current={current ? 'step' : undefined}
            sx={{
              position: 'relative',
              display: 'grid',
              gridTemplateColumns: '28px minmax(0, 1fr) auto',
              columnGap: 2,
              pb: 3,
              // The line down to the next step.
              '&:not(:last-child)::before': {
                content: '""',
                position: 'absolute',
                left: 13,
                top: 28,
                bottom: 0,
                borderLeft: 2,
                borderColor: event && !current ? 'primary.main' : 'divider',
              },
              '&:last-child': { pb: 0 },
            }}
          >
            <Box
              sx={{
                width: 28,
                height: 28,
                borderRadius: '50%',
                display: 'grid',
                placeItems: 'center',
                border: 2,
                borderColor: cancelled ? 'error.main' : event ? 'primary.main' : 'divider',
                bgcolor: current && !cancelled ? 'secondary.main' : 'background.paper',
                color: cancelled
                  ? 'error.main'
                  : current
                    ? 'secondary.contrastText'
                    : 'primary.main',
                '& svg': { fontSize: 17 },
              }}
            >
              {cancelled ? <CloseIcon /> : event ? <CheckIcon /> : null}
            </Box>
            <Typography
              sx={{ fontWeight: current ? 700 : 500, color: event ? undefined : 'text.secondary' }}
            >
              {label}
            </Typography>
            <Typography variant="body2" color="textSecondary" className="numbers">
              {event ? formatIstTime(event.occurred_at) : expected(order, status)}
            </Typography>
          </Box>
        )
      })}
    </Box>
  )
}

/** "about 13:32 IST" for the next step and for the delivery. */
function expected(order: Order, status: OrderStatus): string {
  if (order.next_status?.status === status) {
    return `about ${formatIstTime(order.next_status.expected_at)}`
  }
  return status === 'delivered'
    ? `about ${formatIstTime(order.delivery.estimated_delivery_at)}`
    : ''
}
