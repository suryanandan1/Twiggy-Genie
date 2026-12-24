import Box from '@mui/material/Box'
import Chip from '@mui/material/Chip'
import FormControl from '@mui/material/FormControl'
import FormControlLabel from '@mui/material/FormControlLabel'
import FormHelperText from '@mui/material/FormHelperText'
import FormLabel from '@mui/material/FormLabel'
import Radio from '@mui/material/Radio'
import RadioGroup from '@mui/material/RadioGroup'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'

import MoneyField from '../../components/MoneyField'
import type { Diet } from '../../types/account'
import { fieldErrors } from '../../utils/errors'
import { allergenLabel, DIETS, TRACKED_ALLERGENS } from '../../utils/food'
import { allergenError, type Preferences } from './preferences'

interface PreferenceFieldsProps {
  value: Preferences
  onChange: (value: Preferences) => void
  /** The server's answer to the last attempt to save. */
  error: unknown
}

/** Diet, allergies and budget. The server applies them to every search and cart. */
export default function PreferenceFields({ value, onChange, error }: PreferenceFieldsProps) {
  const errors = fieldErrors(error)
  const allergensError = allergenError(error, value)

  function toggle(allergen: string) {
    const allergens = value.allergens.includes(allergen)
      ? value.allergens.filter((other) => other !== allergen)
      : [...value.allergens, allergen]
    onChange({ ...value, allergens })
  }

  return (
    <Stack spacing={3}>
      <FormControl error={'diet' in errors}>
        <FormLabel id="diet-label">What do you eat?</FormLabel>
        <RadioGroup
          name="diet"
          aria-labelledby="diet-label"
          value={value.diet}
          onChange={(event) => onChange({ ...value, diet: event.target.value as Diet })}
          sx={{ display: 'grid', gridTemplateColumns: { sm: '1fr 1fr' }, gap: 1, mt: 1 }}
        >
          {DIETS.map((option) => (
            <FormControlLabel
              key={option.value}
              value={option.value}
              control={<Radio />}
              label={
                <>
                  <Typography sx={{ fontWeight: 640 }}>{option.label}</Typography>
                  <Typography variant="body2" color="textSecondary">
                    {option.description}
                  </Typography>
                </>
              }
              sx={{
                m: 0,
                py: 1,
                pr: 1.5,
                border: 1,
                borderRadius: 2.5,
                borderColor: value.diet === option.value ? 'primary.main' : 'divider',
                bgcolor: value.diet === option.value ? 'primary.light' : undefined,
              }}
            />
          ))}
        </RadioGroup>
        <FormHelperText>{errors.diet}</FormHelperText>
      </FormControl>

      <Box role="group" aria-labelledby="allergens-label">
        <FormLabel id="allergens-label" component="p" sx={{ m: 0, mb: 1 }}>
          Allergies
        </FormLabel>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2 }}>
          {TRACKED_ALLERGENS.map((allergen) => {
            const chosen = value.allergens.includes(allergen)
            return (
              <Chip
                key={allergen}
                label={allergenLabel(allergen)}
                color={chosen ? 'primary' : 'default'}
                variant={chosen ? 'filled' : 'outlined'}
                aria-pressed={chosen}
                onClick={() => toggle(allergen)}
              />
            )
          })}
        </Box>
        <TextField
          name="other-allergens"
          label="Other allergies, separated by commas"
          value={value.otherAllergens}
          onChange={(event) => onChange({ ...value, otherAllergens: event.target.value })}
          error={allergensError !== undefined}
          helperText={
            allergensError ??
            'Menus do not declare fish, sesame and similar. If you add one, no dish can be shown as safe for you.'
          }
        />
      </Box>

      <MoneyField
        name="budget"
        label="Budget per order"
        value={value.budget}
        onChange={(budget) => onChange({ ...value, budget })}
        error={'default_budget' in errors}
        helperText={
          errors.default_budget ??
          'Compared with the full amount to pay, with GST and delivery. Leave empty for no limit.'
        }
      />
    </Stack>
  )
}
