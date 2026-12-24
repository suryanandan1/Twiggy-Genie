import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import FormControlLabel from '@mui/material/FormControlLabel'
import MenuItem from '@mui/material/MenuItem'
import Slider from '@mui/material/Slider'
import Stack from '@mui/material/Stack'
import Switch from '@mui/material/Switch'
import TextField from '@mui/material/TextField'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Typography from '@mui/material/Typography'
import { type ReactNode, useId, useState } from 'react'

import type { Profile } from '../../types/account'
import { allergenLabel, dietLabel, dietsAllowedBy, TRACKED_ALLERGENS } from '../../utils/food'
import { formatInr } from '../../utils/format'
import { CLEARED, countActive, type Filters, MAX_SPICE } from './filters'

const PRICE = { min: 100, max: 700, step: 50 } // at the right end: any price

interface FilterPanelProps {
  filters: Filters
  onChange: (changes: Partial<Filters>) => void
  profile: Profile | null
  /** Delivery times need a place to deliver to. */
  knowsLocation: boolean
}

export default function FilterPanel({
  filters,
  onChange,
  profile,
  knowsLocation,
}: FilterPanelProps) {
  const fromProfile = profile?.allergens ?? []

  function toggleAllergen(allergen: string) {
    const chosen = filters.allergens.includes(allergen)
      ? filters.allergens.filter((other) => other !== allergen)
      : [...filters.allergens, allergen]
    onChange({ allergens: chosen })
  }

  return (
    <Stack spacing={3}>
      <TextField
        select
        size="small"
        label="Diet"
        value={filters.diet}
        onChange={(event) => onChange({ diet: event.target.value })}
        slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}
      >
        <MenuItem value="">
          {profile?.diet ? `${dietLabel(profile.diet)} (your profile)` : 'Any'}
        </MenuItem>
        {dietsAllowedBy(profile?.diet)
          .filter((option) => option.value !== profile?.diet)
          .map((option) => (
            <MenuItem key={option.value} value={option.value}>
              {option.label}
            </MenuItem>
          ))}
      </TextField>

      <Group label="Leave out dishes with">
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
          {TRACKED_ALLERGENS.map((allergen) => {
            const locked = fromProfile.includes(allergen)
            const chosen = locked || filters.allergens.includes(allergen)
            return (
              <Chip
                key={allergen}
                label={allergenLabel(allergen)}
                size="small"
                color={chosen ? 'primary' : 'default'}
                variant={chosen ? 'filled' : 'outlined'}
                // An allergy from the profile cannot be switched off in a search.
                disabled={locked}
                aria-pressed={chosen}
                onClick={() => toggleAllergen(allergen)}
                sx={{ '&.Mui-disabled': { opacity: 0.8 } }}
              />
            )
          })}
        </Box>
        {fromProfile.length > 0 ? (
          <Typography variant="caption" component="p" color="textSecondary" sx={{ mt: 1 }}>
            Always left out for you: {fromProfile.map(allergenLabel).join(', ')}.
          </Typography>
        ) : null}
      </Group>

      <DraftSlider
        label="Spice"
        describe={([low, high]) =>
          low === 0 && high === MAX_SPICE ? 'Any' : low === high ? `${low}` : `${low} to ${high}`
        }
        value={[filters.minSpice, filters.maxSpice]}
        min={0}
        max={MAX_SPICE}
        step={1}
        thumbs={['Mildest', 'Hottest']}
        onCommit={([minSpice, maxSpice]) => onChange({ minSpice, maxSpice })}
      />

      <DraftSlider
        label="Price per dish"
        describe={([price]) => (price >= PRICE.max ? 'Any' : `Up to ${formatInr(price)}`)}
        value={[Math.min(filters.maxPrice ?? PRICE.max, PRICE.max)]}
        {...PRICE}
        thumbs={['Highest price']}
        onCommit={([price]) => onChange({ maxPrice: price >= PRICE.max ? null : price })}
      />

      <Choice
        label="Rating"
        value={filters.minRating}
        options={[3.5, 4, 4.5]}
        describe={(rating) => `${rating}+`}
        onChange={(minRating) => onChange({ minRating })}
      />

      <Choice
        label="Delivered within (minutes)"
        value={filters.maxEta}
        options={[30, 45, 60]}
        describe={String}
        onChange={(maxEta) => onChange({ maxEta })}
        disabled={!knowsLocation}
        hint={knowsLocation ? undefined : 'Choose a city first.'}
      />

      <FormControlLabel
        control={
          <Switch
            checked={filters.includeClosed}
            onChange={(event) => onChange({ includeClosed: event.target.checked })}
          />
        }
        label="Also show closed restaurants"
      />

      {countActive(filters) > 0 ? (
        <Button onClick={() => onChange(CLEARED)} sx={{ alignSelf: 'flex-start' }}>
          Clear filters
        </Button>
      ) : null}
    </Stack>
  )
}

function Group({ label, value, children }: { label: string; value?: string; children: ReactNode }) {
  return (
    <Box role="group" aria-label={label}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 1 }}>
        <Typography variant="body2" sx={{ fontWeight: 640 }}>
          {label}
        </Typography>
        {value ? (
          <Typography variant="body2" color="textSecondary" className="numbers">
            {value}
          </Typography>
        ) : null}
      </Stack>
      {children}
    </Box>
  )
}

interface DraftSliderProps {
  label: string
  value: number[]
  min: number
  max: number
  step: number
  /** What a screen reader calls each handle. */
  thumbs: string[]
  describe: (value: number[]) => string
  onCommit: (value: number[]) => void
}

/** A slider that moves freely while dragged and searches only when released. */
function DraftSlider({ label, value, thumbs, describe, onCommit, ...range }: DraftSliderProps) {
  const [draft, setDraft] = useState(value)
  const [applied, setApplied] = useState(value)
  // The filters changed elsewhere, e.g. "Clear filters" or the Back button.
  if (applied.join() !== value.join()) {
    setApplied(value)
    setDraft(value)
  }
  const asList = (next: number | number[]) => (Array.isArray(next) ? next : [next])
  return (
    <Group label={label} value={describe(draft)}>
      <Box sx={{ px: 1.25 }}>
        <Slider
          {...range}
          size="small"
          value={draft.length === 1 ? draft[0] : draft}
          getAriaLabel={(index) => `${label}: ${thumbs[index]}`}
          getAriaValueText={(_value, index) =>
            draft.length === 1 ? describe(draft) : `${draft[index]}`
          }
          onChange={(_event, next) => setDraft(asList(next))}
          onChangeCommitted={(_event, next) => onCommit(asList(next))}
        />
      </Box>
    </Group>
  )
}

interface ChoiceProps {
  label: string
  value: number | null
  options: number[]
  describe: (value: number) => string
  onChange: (value: number | null) => void
  disabled?: boolean
  hint?: string
}

/** One of a few numbers, or "Any". */
function Choice({ label, value, options, describe, onChange, disabled, hint }: ChoiceProps) {
  const hintId = useId()
  return (
    <Group label={label}>
      <ToggleButtonGroup
        exclusive
        fullWidth
        size="small"
        color="primary"
        disabled={disabled}
        value={value ?? 'any'}
        aria-label={label}
        aria-describedby={hint ? hintId : undefined}
        onChange={(_event, next: number | 'any' | null) => {
          if (next !== null) onChange(next === 'any' ? null : next)
        }}
      >
        <ToggleButton value="any">Any</ToggleButton>
        {options.map((option) => (
          <ToggleButton key={option} value={option}>
            {describe(option)}
          </ToggleButton>
        ))}
      </ToggleButtonGroup>
      {hint ? (
        <Typography id={hintId} variant="caption" color="textSecondary">
          {hint}
        </Typography>
      ) : null}
    </Group>
  )
}
