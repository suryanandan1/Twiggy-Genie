import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import FormControlLabel from '@mui/material/FormControlLabel'
import LinearProgress from '@mui/material/LinearProgress'
import Link from '@mui/material/Link'
import MenuItem from '@mui/material/MenuItem'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Switch from '@mui/material/Switch'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { useState } from 'react'
import { Link as RouterLink, useParams } from 'react-router'

import { fetchMenu } from '../api/catalog'
import EmptyState from '../components/EmptyState'
import ErrorState from '../components/ErrorState'
import Katori from '../components/Katori'
import PageHeader from '../components/PageHeader'
import RatingTag from '../components/RatingTag'
import { useAuth } from '../context/auth'
import CartPanel from '../features/cart/CartPanel'
import DishRow from '../features/catalog/DishRow'
import { SORTS } from '../features/catalog/filters'
import SearchBox from '../features/catalog/SearchBox'
import { availabilityText, restaurantFacts } from '../features/catalog/text'
import { useResource } from '../hooks/useResource'
import type { Restaurant } from '../types/catalog'
import { errorCode } from '../utils/errors'
import { plural } from '../utils/format'

export default function RestaurantPage() {
  const { restaurantId = '' } = useParams()
  const { user } = useAuth()
  const [words, setWords] = useState('')
  const [sort, setSort] = useState('recommended')
  const [showAll, setShowAll] = useState(false)

  const request = {
    q: words,
    sort,
    limit: 100,
    include_unsuitable: showAll,
    include_unavailable: showAll,
  }
  const { data, error, loading, reload } = useResource(
    `menu:${restaurantId}:${JSON.stringify(request)}`,
    (signal) => fetchMenu(restaurantId, request, signal),
    { keepPrevious: true },
  )

  if (errorCode(error) === 'restaurant_not_found') {
    return (
      <EmptyState
        isPage
        title="There is no such restaurant"
        action={
          <Button variant="contained" component={RouterLink} to="/restaurants">
            See all restaurants
          </Button>
        }
      >
        The link may be old or incomplete.
      </EmptyState>
    )
  }
  if (!data) {
    return error ? <ErrorState error={error} onRetry={reload} /> : <MenuSkeleton />
  }

  return (
    <>
      <Header restaurant={data.restaurant} />
      <Box
        sx={{
          display: 'grid',
          gap: 4,
          alignItems: 'start',
          gridTemplateColumns: user
            ? { xs: 'minmax(0, 1fr)', md: 'minmax(0, 1fr) 360px' }
            : 'minmax(0, 1fr)',
        }}
      >
        <Box component="section" aria-labelledby="menu-title">
          <Typography id="menu-title" variant="h3" component="h2" sx={{ mb: 1.5 }}>
            Menu
          </Typography>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
            <SearchBox label="Search this menu" value={words} onSearch={setWords} />
            <TextField
              select
              size="small"
              label="Sort by"
              value={sort}
              onChange={(event) => setSort(event.target.value)}
              sx={{ width: { sm: 200 } }}
            >
              {SORTS.dishes.map((option) => (
                <MenuItem key={option.value} value={option.value}>
                  {option.label}
                </MenuItem>
              ))}
            </TextField>
          </Stack>
          {data.hidden_dish_count > 0 || showAll ? (
            <FormControlLabel
              sx={{ mt: 1 }}
              control={
                <Switch checked={showAll} onChange={(event) => setShowAll(event.target.checked)} />
              }
              label={
                showAll
                  ? 'Showing the whole menu'
                  : `Show ${plural(data.hidden_dish_count, 'hidden dish', 'hidden dishes')} and why`
              }
            />
          ) : null}
          <Box sx={{ height: 4, mt: 1 }}>
            {loading ? <LinearProgress aria-label="Updating the menu" /> : null}
          </Box>
          {error ? <ErrorState error={error} onRetry={reload} /> : null}
          {data.items.length > 0 ? (
            <Box component="ul" sx={{ listStyle: 'none', p: 0, m: 0 }}>
              {data.items.map((dish) => (
                <DishRow key={dish.id} dish={dish} restaurant={data.restaurant} />
              ))}
            </Box>
          ) : (
            <Typography color="textSecondary" sx={{ py: 3 }}>
              {words
                ? `Nothing on this menu matches “${words}” and your profile.`
                : 'Nothing on this menu fits your profile right now.'}
            </Typography>
          )}
        </Box>
        {user ? (
          <Box sx={{ display: { xs: 'none', md: 'block' }, position: 'sticky', top: 88 }}>
            <CartPanel
              empty={
                <Typography color="textSecondary">Add a dish and it shows up here.</Typography>
              }
            />
          </Box>
        ) : null}
      </Box>
    </>
  )
}

function Header({ restaurant }: { restaurant: Restaurant }) {
  const { availability, delivery, opening_hours: hours, listing_text: listing } = restaurant
  return (
    <>
      <Link component={RouterLink} to="/restaurants" variant="body2">
        All restaurants
      </Link>
      <Stack direction="row" useFlexGap spacing={3} sx={{ alignItems: 'center', mt: 1.5, mb: 3 }}>
        <Box sx={{ display: { xs: 'none', sm: 'block' } }}>
          <Katori food={restaurant.cuisine} size={112} />
        </Box>
        <Box sx={{ '& > div': { mb: 0 } }}>
          <PageHeader title={restaurant.name}>
            <Stack
              direction="row"
              useFlexGap
              spacing={1}
              sx={{ flexWrap: 'wrap', alignItems: 'center' }}
            >
              <RatingTag rating={restaurant.rating} />
              <span>{restaurantFacts(restaurant)}</span>
            </Stack>
            <Typography
              sx={{ color: availability.accepting_orders ? 'success.main' : 'warning.main' }}
            >
              {availabilityText(availability)}
              {hours ? ` · Daily ${hours.opens} to ${hours.closes} IST` : ''}
            </Typography>
            {/* Written by the restaurant. React shows it as plain text. */}
            {listing.description}
          </PageHeader>
        </Box>
      </Stack>
      {delivery.in_your_city === false ? (
        <Alert severity="info" sx={{ mb: 3 }}>
          {restaurant.name} delivers in {restaurant.city}. Your delivery address is in another city,
          so you can look at the menu but not order.
        </Alert>
      ) : null}
    </>
  )
}

function MenuSkeleton() {
  return (
    <Box aria-busy="true" aria-label="Loading the menu">
      <Skeleton width="40%" height={56} />
      <Skeleton width="60%" />
      {[0, 1, 2, 3, 4].map((row) => (
        <Skeleton key={row} variant="rounded" height={84} sx={{ mt: 2 }} />
      ))}
    </Box>
  )
}
