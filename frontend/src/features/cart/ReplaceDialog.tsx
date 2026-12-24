import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import List from '@mui/material/List'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemText from '@mui/material/ListItemText'
import Skeleton from '@mui/material/Skeleton'
import Typography from '@mui/material/Typography'

import { fetchMenu } from '../../api/catalog'
import ErrorState from '../../components/ErrorState'
import VegMark from '../../components/VegMark'
import { useCart } from '../../context/cart'
import { useResource } from '../../hooks/useResource'
import type { CartItem } from '../../types/cart'
import { formatInr } from '../../utils/format'

interface ReplaceDialogProps {
  item: CartItem
  restaurantId: string
  onClose: () => void
}

/** Swap one dish for another of the same restaurant. The quantity stays. */
export default function ReplaceDialog({ item, restaurantId, onClose }: ReplaceDialogProps) {
  const { cart, busy, replaceDish } = useCart()
  // The menu leaves out what the user's profile does not allow.
  const { data, error, loading, reload } = useResource(`replace:${restaurantId}`, (signal) =>
    fetchMenu(restaurantId, { limit: 100 }, signal),
  )
  const inCart = new Set(cart?.items.map((line) => line.dish_id))
  const dishes = data?.items.filter((dish) => !inCart.has(dish.id)) ?? []

  return (
    <Dialog open onClose={busy ? undefined : onClose} aria-labelledby="replace-title" fullWidth>
      <DialogTitle id="replace-title">
        Replace {item.quantity} × {item.name}
      </DialogTitle>
      <DialogContent dividers sx={{ p: 0 }}>
        {error ? <ErrorState error={error} onRetry={reload} /> : null}
        {loading && !data
          ? [0, 1, 2, 3].map((row) => <Skeleton key={row} height={56} sx={{ mx: 3 }} />)
          : null}
        {data && dishes.length === 0 ? (
          <Typography sx={{ p: 3 }}>
            This restaurant has no other dish that suits your profile right now.
          </Typography>
        ) : null}
        <List disablePadding>
          {dishes.map((dish) => (
            <ListItemButton
              key={dish.id}
              divider
              disabled={busy}
              onClick={() => {
                void replaceDish(item, dish)
                onClose()
              }}
              sx={{ gap: 1.5, px: 3 }}
            >
              <VegMark type={dish.veg_type} />
              <ListItemText primary={dish.name} />
              <Typography className="numbers">{formatInr(dish.price)}</Typography>
            </ListItemButton>
          ))}
        </List>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Keep {item.name}</Button>
      </DialogActions>
    </Dialog>
  )
}
