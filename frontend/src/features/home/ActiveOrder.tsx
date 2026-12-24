import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import { Link as RouterLink } from 'react-router'

import { fetchOrders } from '../../api/orders'
import { useResource } from '../../hooks/useResource'
import { formatIstTime } from '../../utils/format'

/** The newest order, while it is on its way. Render it only for a logged-in user. */
export default function ActiveOrder() {
  const { data } = useResource('active-order', (signal) =>
    fetchOrders({ limit: 1, offset: 0 }, signal),
  )
  const order = data?.orders.at(0)
  if (!order || order.status === 'delivered' || order.status === 'cancelled') return null
  return (
    <Alert
      severity="success"
      variant="outlined"
      action={
        <Button color="inherit" component={RouterLink} to={`/orders/${order.reference}`}>
          Track order
        </Button>
      }
    >
      Your order from {order.restaurant.name}: {order.status_label.toLowerCase()}. Expected at{' '}
      {formatIstTime(order.estimated_delivery_at)}.
    </Alert>
  )
}
