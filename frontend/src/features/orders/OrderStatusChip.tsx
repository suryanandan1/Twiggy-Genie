import Chip from '@mui/material/Chip'

import type { OrderStatus } from '../../types/order'

const COLORS = { delivered: 'success', cancelled: 'default' } as const

export default function OrderStatusChip({ status, label }: { status: OrderStatus; label: string }) {
  const color = status === 'delivered' || status === 'cancelled' ? COLORS[status] : 'secondary'
  return <Chip size="small" color={color} label={label} />
}
