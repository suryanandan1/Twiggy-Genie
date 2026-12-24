import Button from '@mui/material/Button'
import Typography from '@mui/material/Typography'
import { Link as RouterLink, useLocation } from 'react-router'

import QuantityStepper from '../../components/QuantityStepper'
import { useAuth } from '../../context/auth'
import { useCart } from '../../context/cart'
import type { Dish, RestaurantBrief } from '../../types/catalog'

/** Why this dish cannot be added at all, or null. The server checks again. */
function blockedBecause(dish: Dish, restaurant: RestaurantBrief): string | null {
  if (restaurant.delivery.in_your_city === false) return `Delivers in ${restaurant.city} only`
  if (!restaurant.availability.accepting_orders) return 'Closed now'
  if (!dish.is_available) return 'Not available'
  if (dish.matches === false) return 'Not for you'
  return null
}

/** "Add", or the quantity buttons once the dish is in the cart. */
export default function AddToCart({
  dish,
  restaurant,
}: {
  dish: Dish
  restaurant: RestaurantBrief
}) {
  const { user } = useAuth()
  const { cart, busy, addDish, setQuantity, removeItem } = useCart()
  const location = useLocation()
  const line = cart?.items.find((item) => item.dish_id === dish.id)

  if (line) {
    return (
      <QuantityStepper
        name={dish.name}
        quantity={line.quantity}
        disabled={busy}
        onChange={(quantity) => void setQuantity(line, quantity)}
        onRemove={() => void removeItem(line)}
      />
    )
  }
  const blocked = blockedBecause(dish, restaurant)
  if (blocked) {
    return (
      <Typography variant="body2" color="textSecondary">
        {blocked}
      </Typography>
    )
  }
  if (!user) {
    return (
      <Button
        size="small"
        variant="outlined"
        component={RouterLink}
        to="/login"
        state={{ from: location }}
      >
        Log in to add
      </Button>
    )
  }
  return (
    <Button
      size="small"
      variant="outlined"
      disabled={busy}
      aria-label={`Add ${dish.name}`}
      onClick={() => void addDish(dish)}
      sx={{ minWidth: 88 }}
    >
      Add
    </Button>
  )
}
