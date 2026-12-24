import TuneIcon from '@mui/icons-material/Tune'
import Badge from '@mui/material/Badge'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Drawer from '@mui/material/Drawer'
import Link from '@mui/material/Link'
import MenuItem from '@mui/material/MenuItem'
import Stack from '@mui/material/Stack'
import Tab from '@mui/material/Tab'
import Tabs from '@mui/material/Tabs'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { useState } from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router'

import { fetchCities, fetchCuisines, searchDishes, searchRestaurants } from '../api/catalog'
import PageHeader from '../components/PageHeader'
import { useAuth } from '../context/auth'
import { useProfile } from '../context/profile'
import DishRow from '../features/catalog/DishRow'
import FilterPanel from '../features/catalog/FilterPanel'
import { countActive, type Filters, readFilters, writeFilters } from '../features/catalog/filters'
import RestaurantCard from '../features/catalog/RestaurantCard'
import Results from '../features/catalog/Results'
import SearchBox from '../features/catalog/SearchBox'
import { useResource } from '../hooks/useResource'
import { profileRules } from '../utils/profile'

/** Find restaurants and dishes. The server applies the user's profile to every search. */
export default function DiscoverPage() {
  const { user } = useAuth()
  const { profile } = useProfile()
  const [params, setParams] = useSearchParams()
  const [panelOpen, setPanelOpen] = useState(false)

  const fromAddress = readFilters(params)
  // A logged-in user's city comes from the profile; the server refuses another.
  const filters = user ? { ...fromAddress, city: '' } : fromAddress
  const city = profile?.city ?? (filters.city || undefined)

  const cities = useResource(user ? null : 'cities', fetchCities)
  const cuisines = useResource(`cuisines:${city ?? ''}`, (signal) => fetchCuisines(city, signal), {
    keepPrevious: true,
  })

  function change(changes: Partial<Filters>) {
    // Any other filter starts again at page 1.
    setParams(writeFilters({ ...filters, page: 1, ...changes }), { preventScrollReset: true })
  }

  const panel = (
    <FilterPanel
      filters={filters}
      onChange={change}
      profile={profile}
      knowsLocation={city !== undefined}
    />
  )
  const filterButton = (
    <Button
      variant="outlined"
      startIcon={
        <Badge badgeContent={countActive(filters)} color="secondary">
          <TuneIcon />
        </Badge>
      }
      onClick={() => setPanelOpen(true)}
      sx={{ display: { md: 'none' } }}
    >
      Filters
    </Button>
  )

  return (
    <>
      <PageHeader title="Restaurants">
        {profile ? (
          <>
            Always applied: {profileRules(profile).join(', ')}.{' '}
            <Link component={RouterLink} to="/profile">
              Change
            </Link>
          </>
        ) : (
          'Browse every menu. Log in, and your diet, allergies and budget apply to each search.'
        )}
      </PageHeader>

      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
        <SearchBox
          label="Search a dish, cuisine or restaurant"
          value={filters.q}
          onSearch={(q) => change({ q })}
        />
        {user ? null : (
          <TextField
            select
            size="small"
            label="City"
            value={cities.data ? filters.city : ''}
            onChange={(event) => change({ city: event.target.value, maxEta: null })}
            slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}
            sx={{ width: { sm: 200 } }}
          >
            <MenuItem value="">All cities</MenuItem>
            {cities.data?.items.map((option) => (
              <MenuItem key={option.name} value={option.name}>
                {option.name}
              </MenuItem>
            ))}
          </TextField>
        )}
      </Stack>

      <Stack
        direction="row"
        spacing={1}
        role="group"
        aria-label="Cuisine"
        sx={{ overflowX: 'auto', py: 2, mx: { xs: -2, sm: 0 }, px: { xs: 2, sm: 0 } }}
      >
        <Chip
          label="All cuisines"
          color={filters.cuisine ? 'default' : 'primary'}
          variant={filters.cuisine ? 'outlined' : 'filled'}
          aria-pressed={!filters.cuisine}
          onClick={() => change({ cuisine: '' })}
        />
        {cuisines.data?.items.map(({ name }) => {
          const chosen = name.toLowerCase() === filters.cuisine.toLowerCase()
          return (
            <Chip
              key={name}
              label={name}
              color={chosen ? 'primary' : 'default'}
              variant={chosen ? 'filled' : 'outlined'}
              aria-pressed={chosen}
              onClick={() => change({ cuisine: chosen ? '' : name })}
            />
          )
        })}
      </Stack>

      <Tabs
        value={filters.view}
        onChange={(_event, view: Filters['view']) => change({ view, sort: 'recommended' })}
        aria-label="What to list"
        sx={{ borderBottom: 1, borderColor: 'divider', mb: 3 }}
      >
        <Tab value="restaurants" label="Restaurants" />
        <Tab value="dishes" label="Dishes" />
      </Tabs>

      <Box
        sx={{
          display: 'grid',
          gap: 4,
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '264px minmax(0, 1fr)' },
          alignItems: 'start',
        }}
      >
        <Box component="aside" aria-label="Filters" sx={{ display: { xs: 'none', md: 'block' } }}>
          {panel}
        </Box>
        {filters.view === 'restaurants' ? (
          <Results
            key="restaurants"
            filters={filters}
            onChange={change}
            load={searchRestaurants}
            one="restaurant"
            many="restaurants"
            tools={filterButton}
          >
            {(items) => (
              <Box
                component="ul"
                sx={{
                  listStyle: 'none',
                  p: 0,
                  m: 0,
                  display: 'grid',
                  gap: 2,
                  gridTemplateColumns: {
                    xs: 'minmax(0, 1fr)',
                    lg: 'repeat(2, minmax(0, 1fr))',
                  },
                }}
              >
                {items.map((restaurant) => (
                  <RestaurantCard key={restaurant.id} restaurant={restaurant} />
                ))}
              </Box>
            )}
          </Results>
        ) : (
          <Results
            key="dishes"
            filters={filters}
            onChange={change}
            load={searchDishes}
            one="dish"
            many="dishes"
            tools={filterButton}
          >
            {(items) => (
              <Box component="ul" sx={{ listStyle: 'none', p: 0, m: 0 }}>
                {items.map((dish) => (
                  <DishRow key={dish.id} dish={dish} restaurant={dish.restaurant} showRestaurant />
                ))}
              </Box>
            )}
          </Results>
        )}
      </Box>

      <Drawer
        anchor="bottom"
        open={panelOpen}
        onClose={() => setPanelOpen(false)}
        slotProps={{ paper: { sx: { borderRadius: '16px 16px 0 0', maxHeight: '88dvh' } } }}
      >
        <Box sx={{ p: 3 }} role="region" aria-label="Filters">
          <Typography variant="h3" component="h2" sx={{ mb: 2.5 }}>
            Filters
          </Typography>
          {panel}
          <Button
            fullWidth
            size="large"
            variant="contained"
            onClick={() => setPanelOpen(false)}
            sx={{ mt: 3 }}
          >
            Show results
          </Button>
        </Box>
      </Drawer>
    </>
  )
}
