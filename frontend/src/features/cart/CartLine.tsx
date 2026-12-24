import SwapIcon from '@mui/icons-material/SwapHoriz'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import QuantityStepper from '../../components/QuantityStepper'
import VegMark from '../../components/VegMark'
import { useCart } from '../../context/cart'
import type { CartIssue, CartItem } from '../../types/cart'
import { formatInr } from '../../utils/format'

interface CartLineProps {
  item: CartItem
  issues: CartIssue[]
  /** Offer "Replace". Left out where there is little room. */
  onReplace?: (item: CartItem) => void
}

export default function CartLine({ item, issues, onReplace }: CartLineProps) {
  const { busy, setQuantity, removeItem } = useCart()
  return (
    <Box component="li" sx={{ py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline' }}>
        <Box sx={{ alignSelf: 'center', display: 'flex' }}>
          <VegMark type={item.veg_type} />
        </Box>
        <Typography component="h3" sx={{ fontWeight: 640, flexGrow: 1, minWidth: 0 }}>
          {item.name}
        </Typography>
        <Typography className="numbers" sx={{ fontWeight: 640 }}>
          {formatInr(item.line_total)}
        </Typography>
      </Stack>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mt: 1 }}>
        <QuantityStepper
          name={item.name}
          quantity={item.quantity}
          disabled={busy}
          onChange={(quantity) => void setQuantity(item, quantity)}
          onRemove={() => void removeItem(item)}
        />
        <Typography variant="body2" color="textSecondary" className="numbers">
          {formatInr(item.unit_price)} each
        </Typography>
        {onReplace ? (
          <Button
            size="small"
            startIcon={<SwapIcon />}
            disabled={busy}
            aria-label={`Replace ${item.name}`}
            onClick={() => onReplace(item)}
            sx={{ ml: 'auto !important' }}
          >
            Replace
          </Button>
        ) : null}
      </Stack>
      {issues.map((issue) => (
        <Typography key={issue.code} variant="body2" color="error" sx={{ mt: 1 }}>
          {issue.message}
        </Typography>
      ))}
    </Box>
  )
}
