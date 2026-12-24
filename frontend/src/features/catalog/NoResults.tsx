import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import { Link as RouterLink } from 'react-router'

import EmptyState from '../../components/EmptyState'
import type { AppliedFilters } from '../../types/catalog'
import { allergenLabel } from '../../utils/food'
import { CLEARED, countActive, type Filters } from './filters'

interface NoResultsProps {
  applied: AppliedFilters
  filters: Filters
  onChange: (changes: Partial<Filters>) => void
}

/** Why a search found nothing, and the way out that fits the reason. */
export default function NoResults({ applied, filters, onChange }: NoResultsProps) {
  if (applied.unverifiable_allergens.length > 0) {
    const words = applied.unverifiable_allergens.map(allergenLabel).join(' and ')
    return (
      <EmptyState
        title={`Menus here cannot be checked for ${words}`}
        action={
          <Button variant="contained" component={RouterLink} to="/profile">
            Open my profile
          </Button>
        }
      >
        Your profile lists an allergy to {words}, and the restaurants do not declare it. So no dish
        can be shown as safe for you. Your allergies are in your profile.
      </EmptyState>
    )
  }
  return (
    <EmptyState
      title={filters.includeClosed ? 'Nothing matches' : 'Nothing open matches right now'}
      action={
        <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
          {filters.includeClosed ? null : (
            <Button variant="contained" onClick={() => onChange({ includeClosed: true })}>
              Include closed restaurants
            </Button>
          )}
          {countActive(filters) > 0 || filters.q || filters.cuisine ? (
            <Button variant="outlined" onClick={() => onChange({ ...CLEARED, q: '', cuisine: '' })}>
              Clear search and filters
            </Button>
          ) : null}
        </Stack>
      }
    >
      One dish has to meet every filter at the same time. Try fewer words or a wider filter
      {filters.includeClosed ? '.' : ', or look at restaurants that open later.'}
    </EmptyState>
  )
}
