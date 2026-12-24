import Box from '@mui/material/Box'
import Card from '@mui/material/Card'
import Link from '@mui/material/Link'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { Link as RouterLink } from 'react-router'

import Katori from '../../components/Katori'
import RatingTag from '../../components/RatingTag'
import VegMark from '../../components/VegMark'
import type { RestaurantResult } from '../../types/catalog'
import { formatInr, plural } from '../../utils/format'
import { availabilityText, restaurantFacts } from './text'

/** A restaurant with the dishes that match the search. The whole card is one link. */
export default function RestaurantCard({ restaurant }: { restaurant: RestaurantResult }) {
  const open = restaurant.availability.accepting_orders
  return (
    <Card
      component="li"
      sx={{
        position: 'relative',
        display: 'flex',
        flexDirection: 'column',
        p: 2.5,
        transition: 'border-color 120ms',
        '&:hover, &:focus-within': { borderColor: 'primary.main' },
      }}
    >
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
        <Box sx={{ opacity: open ? 1 : 0.5 }}>
          <Katori food={restaurant.cuisine} size={68} />
        </Box>
        <Box sx={{ minWidth: 0, flexGrow: 1 }}>
          <Stack
            direction="row"
            spacing={1}
            sx={{ alignItems: 'flex-start', justifyContent: 'space-between' }}
          >
            <Typography variant="h3" component="h2">
              <Link
                component={RouterLink}
                to={`/restaurants/${restaurant.id}`}
                color="inherit"
                underline="hover"
                // Stretched over the card, so a click anywhere opens the menu.
                sx={{ '&::after': { content: '""', position: 'absolute', inset: 0 } }}
              >
                {restaurant.name}
              </Link>
            </Typography>
            <RatingTag rating={restaurant.rating} />
          </Stack>
          <Typography variant="body2" color="textSecondary">
            {restaurantFacts(restaurant)}
          </Typography>
          <Typography variant="body2" sx={{ color: open ? 'success.main' : 'warning.main' }}>
            {availabilityText(restaurant.availability)}
          </Typography>
        </Box>
      </Stack>

      <Box component="ul" sx={{ listStyle: 'none', p: 0, m: 0, mt: 2, flexGrow: 1 }}>
        {restaurant.matching_dishes.map((dish) => (
          <Stack
            key={dish.id}
            component="li"
            direction="row"
            spacing={1}
            sx={{ alignItems: 'center', typography: 'body2', py: 0.5 }}
          >
            <VegMark type={dish.veg_type} />
            <Box component="span" sx={{ flexGrow: 1, minWidth: 0 }}>
              {dish.name}
            </Box>
            {dish.eta_minutes !== null ? (
              <Box component="span" sx={{ color: 'text.secondary', whiteSpace: 'nowrap' }}>
                {dish.eta_minutes} min
              </Box>
            ) : null}
            <Box
              component="span"
              className="numbers"
              sx={{ fontWeight: 640, minWidth: 52, textAlign: 'right' }}
            >
              {formatInr(dish.price)}
            </Box>
          </Stack>
        ))}
      </Box>
      <Typography variant="body2" color="textSecondary" sx={{ mt: 1 }}>
        {plural(restaurant.matching_dish_count, 'dish suits', 'dishes suit')} this search, from{' '}
        {formatInr(restaurant.cheapest_matching_price)}
      </Typography>
    </Card>
  )
}
