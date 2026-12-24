import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useState } from 'react'
import { Link as RouterLink } from 'react-router'

import ConfirmDialog from '../components/ConfirmDialog'
import PageHeader from '../components/PageHeader'
import { useCart } from '../context/cart'
import CartPanel from '../features/cart/CartPanel'
import ReplaceDialog from '../features/cart/ReplaceDialog'
import type { CartItem } from '../types/cart'

export default function CartPage() {
  const { cart, busy, clear } = useCart()
  const [replacing, setReplacing] = useState<CartItem | null>(null)
  const [emptying, setEmptying] = useState(false)
  const filled = cart !== null && cart.items.length > 0

  return (
    <Box sx={{ maxWidth: 720, mx: 'auto' }}>
      <PageHeader
        title="Cart"
        actions={
          filled ? (
            <Stack direction="row" spacing={1}>
              <Button component={RouterLink} to={`/restaurants/${cart.restaurant?.id ?? ''}`}>
                Add more dishes
              </Button>
              <Button color="error" disabled={busy} onClick={() => setEmptying(true)}>
                Empty cart
              </Button>
            </Stack>
          ) : null
        }
      />
      <CartPanel
        title={filled ? 'Your order so far' : 'Nothing here yet'}
        onReplace={setReplacing}
        empty={
          <Stack spacing={2} sx={{ alignItems: 'flex-start' }}>
            <Typography color="textSecondary">
              Pick dishes from a menu, or tell the genie what you feel like eating.
            </Typography>
            <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
              <Button variant="contained" component={RouterLink} to="/restaurants">
                Browse restaurants
              </Button>
              <Button variant="outlined" component={RouterLink} to="/genie">
                Ask the genie
              </Button>
            </Stack>
          </Stack>
        }
      />
      {replacing && cart?.restaurant ? (
        <ReplaceDialog
          item={replacing}
          restaurantId={cart.restaurant.id}
          onClose={() => setReplacing(null)}
        />
      ) : null}
      {emptying ? (
        <ConfirmDialog
          title="Empty your cart?"
          confirmLabel="Empty cart"
          cancelLabel="Keep it"
          danger
          busy={busy}
          onCancel={() => setEmptying(false)}
          onConfirm={() => void clear().then(() => setEmptying(false))}
        >
          <Typography>All dishes are removed. You can add them again from the menu.</Typography>
        </ConfirmDialog>
      ) : null}
    </Box>
  )
}
