import MenuItem from '@mui/material/MenuItem'
import TextField from '@mui/material/TextField'

import { fetchCities } from '../../api/catalog'
import { useResource } from '../../hooks/useResource'

interface CitySelectProps {
  value: string
  onChange: (city: string) => void
  error?: string
  hint?: string
  required?: boolean
}

/** The cities that have restaurants, from the server. */
export default function CitySelect({ value, onChange, error, hint, required }: CitySelectProps) {
  const cities = useResource('cities', fetchCities)
  const names = cities.data?.items.map((city) => city.name) ?? []
  const failed = cities.error
    ? 'The list of cities could not be loaded. Reload the page to try again.'
    : undefined
  return (
    <TextField
      select
      required={required}
      name="city"
      label="Delivery city"
      value={names.includes(value) ? value : ''}
      onChange={(event) => onChange(event.target.value)}
      error={error !== undefined || failed !== undefined}
      helperText={error ?? failed ?? hint}
    >
      {names.map((name) => (
        <MenuItem key={name} value={name}>
          {name}
        </MenuItem>
      ))}
    </TextField>
  )
}
