import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import type { ReactNode } from 'react'

import type { Pricing } from '../../types/cart'
import { formatInr } from '../../utils/format'

type Amounts = Pick<Pricing, 'subtotal' | 'taxes' | 'delivery_fee' | 'total'>

/** Food + GST + delivery = total. Every amount comes from the server. */
export default function Totals({ pricing }: { pricing: Amounts }) {
  return (
    <Stack component="dl" spacing={0.75} sx={{ m: 0 }}>
      <Row label="Food">{formatInr(pricing.subtotal)}</Row>
      <Row label="GST">{formatInr(pricing.taxes)}</Row>
      <Row label="Delivery">{formatInr(pricing.delivery_fee)}</Row>
      <Row label="Total" strong>
        {formatInr(pricing.total)}
      </Row>
    </Stack>
  )
}

function Row({
  label,
  strong = false,
  children,
}: {
  label: string
  strong?: boolean
  children: ReactNode
}) {
  return (
    <Box
      sx={{
        display: 'flex',
        justifyContent: 'space-between',
        gap: 2,
        ...(strong
          ? { pt: 1, borderTop: 1, borderColor: 'divider', typography: 'h4' }
          : { typography: 'body2' }),
      }}
    >
      <Box component="dt">{label}</Box>
      <Box component="dd" className="numbers" sx={{ m: 0 }}>
        {children}
      </Box>
    </Box>
  )
}
