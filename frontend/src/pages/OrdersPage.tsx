import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Card from '@mui/material/Card'
import CardActionArea from '@mui/material/CardActionArea'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { Link as RouterLink, useSearchParams } from 'react-router'

import { fetchOrders } from '../api/orders'
import EmptyState from '../components/EmptyState'
import ErrorState from '../components/ErrorState'
import PageHeader from '../components/PageHeader'
import OrderStatusChip from '../features/orders/OrderStatusChip'
import { useResource } from '../hooks/useResource'
import type { OrderSummary } from '../types/order'
import { formatInr, formatIstDateTime, plural } from '../utils/format'

const PAGE_SIZE = 10

export default function OrdersPage() {
  const [params] = useSearchParams()
  const page = Math.max(1, Math.trunc(Number(params.get('page'))) || 1)
  const offset = (page - 1) * PAGE_SIZE
  const { data, error, reload } = useResource(`orders:${page}`, (signal) =>
    fetchOrders({ limit: PAGE_SIZE, offset }, signal),
  )

  return (
    <Box sx={{ maxWidth: 720, mx: 'auto' }}>
      <PageHeader title="Orders" />
      {error ? <ErrorState error={error} onRetry={reload} /> : null}
      {!data && !error ? (
        <Stack spacing={1.5} aria-busy="true" aria-label="Loading your orders">
          {[0, 1, 2].map((row) => (
            <Skeleton key={row} variant="rounded" height={88} />
          ))}
        </Stack>
      ) : null}
      {data && data.orders.length === 0 ? (
        <EmptyState
          title={page === 1 ? 'No orders yet' : 'No more orders'}
          action={
            <Button
              variant="contained"
              component={RouterLink}
              to={page === 1 ? '/genie' : '/orders'}
            >
              {page === 1 ? 'Ask the genie' : 'Back to the newest'}
            </Button>
          }
        >
          {page === 1 ? 'Your orders and their progress will be listed here.' : 'That was all.'}
        </EmptyState>
      ) : null}
      <Stack component="ul" spacing={1.5} sx={{ listStyle: 'none', p: 0, m: 0 }}>
        {data?.orders.map((order) => (
          <OrderRow key={order.reference} order={order} />
        ))}
      </Stack>
      {page > 1 || data?.next_offset ? (
        <Stack direction="row" sx={{ justifyContent: 'space-between', mt: 3 }}>
          <Button disabled={page === 1} component={RouterLink} to={`/orders?page=${page - 1}`}>
            Newer
          </Button>
          <Button
            disabled={!data?.next_offset}
            component={RouterLink}
            to={`/orders?page=${page + 1}`}
          >
            Older
          </Button>
        </Stack>
      ) : null}
    </Box>
  )
}

function OrderRow({ order }: { order: OrderSummary }) {
  return (
    <Card component="li">
      <CardActionArea component={RouterLink} to={`/orders/${order.reference}`} sx={{ p: 2 }}>
        <Stack
          direction="row"
          spacing={2}
          sx={{ alignItems: 'center', justifyContent: 'space-between' }}
        >
          <div>
            <Typography variant="h4" component="h2">
              {order.restaurant.name}
            </Typography>
            <Typography variant="body2" color="textSecondary">
              {plural(order.item_count, 'item')}, {formatInr(order.total)} ·{' '}
              {formatIstDateTime(order.placed_at)} · {order.reference}
            </Typography>
          </div>
          <OrderStatusChip status={order.status} label={order.status_label} />
        </Stack>
      </CardActionArea>
    </Card>
  )
}
