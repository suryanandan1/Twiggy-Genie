import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { type FormEvent, useState } from 'react'
import { Link as RouterLink } from 'react-router'

import ErrorState from '../components/ErrorState'
import FormError from '../components/FormError'
import PageHeader from '../components/PageHeader'
import { useAuth } from '../context/auth'
import { useCart } from '../context/cart'
import { useNotify } from '../context/notifications'
import { useProfile } from '../context/profile'
import PreferenceFields from '../features/profile/PreferenceFields'
import { allergenWords, budgetValue, preferencesOf } from '../features/profile/preferences'
import { useSubmit } from '../hooks/useSubmit'
import type { Profile } from '../types/account'
import { fieldErrors } from '../utils/errors'
import { allergenLabel } from '../utils/food'

export default function ProfilePage() {
  const { profile, error, reload } = useProfile()
  return (
    <Box sx={{ maxWidth: 720, mx: 'auto' }}>
      <PageHeader title="Profile">
        The server applies these rules to every search and every cart, whoever fills it: you, the
        genie or another AI client.
      </PageHeader>
      {profile ? <ProfileForm profile={profile} /> : null}
      {!profile && error ? <ErrorState error={error} onRetry={reload} /> : null}
      {!profile && !error ? <Skeleton variant="rounded" height={480} /> : null}
    </Box>
  )
}

function ProfileForm({ profile }: { profile: Profile }) {
  const { user } = useAuth()
  const { save } = useProfile()
  const { refresh } = useCart()
  const notify = useNotify()
  const [name, setName] = useState(profile.name ?? '')
  const [preferences, setPreferences] = useState(() => preferencesOf(profile))

  const { busy, error, submit } = useSubmit(async () => {
    const saved = await save({
      name: name.trim(),
      diet: preferences.diet || undefined,
      allergens: allergenWords(preferences),
      default_budget: budgetValue(preferences),
    })
    // Show what the server understood: "milk" is saved as the allergen "dairy".
    setPreferences(preferencesOf(saved))
    notify('Profile saved')
    void refresh() // the new rules may not fit what is in the cart
  })

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void submit()
  }

  const errors = fieldErrors(error)
  const uncheckable = profile.untracked_allergens.map(allergenLabel).join(' or ')
  return (
    <Stack spacing={4}>
      <Stack component="form" spacing={3} onSubmit={onSubmit}>
        <TextField
          required
          name="name"
          label="Name"
          autoComplete="name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          error={'name' in errors}
          helperText={errors.name ?? user?.email}
        />
        {uncheckable ? (
          <Alert severity="warning">
            No menu says whether a dish contains {uncheckable}. To keep you safe, no dish is offered
            to you while that allergy is listed.
          </Alert>
        ) : null}
        <PreferenceFields value={preferences} onChange={setPreferences} error={error} />
        <FormError error={error} fields={['name', 'diet', 'allergens', 'default_budget']} />
        <Button
          type="submit"
          size="large"
          variant="contained"
          loading={busy}
          sx={{ alignSelf: 'flex-start' }}
        >
          Save profile
        </Button>
      </Stack>
      <Box component="section" sx={{ p: 2.5, borderRadius: 3, bgcolor: 'sunken' }}>
        <Typography variant="h3" component="h2">
          Delivery address
        </Typography>
        <Typography color="textSecondary" sx={{ mt: 0.5, mb: 1.5 }}>
          {addressText(profile)}
        </Typography>
        <Button variant="outlined" component={RouterLink} to="/profile/address">
          Change address
        </Button>
      </Box>
    </Stack>
  )
}

function addressText({ delivery_address: address }: Profile): string {
  if (!address) return 'Not set yet. You need one to order.'
  return [address.line1, address.line2, address.city, address.pincode].filter(Boolean).join(', ')
}
