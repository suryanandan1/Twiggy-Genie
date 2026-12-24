import Button from '@mui/material/Button'
import Link from '@mui/material/Link'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { type FormEvent, useState } from 'react'
import { Link as RouterLink, Navigate, useLocation } from 'react-router'

import FormError from '../components/FormError'
import { useAuth } from '../context/auth'
import AuthPage from '../features/auth/AuthPage'
import PasswordField from '../features/auth/PasswordField'
import { useReturnPath } from '../features/auth/useReturnPath'
import CitySelect from '../features/profile/CitySelect'
import PreferenceFields from '../features/profile/PreferenceFields'
import { allergenWords, budgetValue, NO_PREFERENCES } from '../features/profile/preferences'
import { useSubmit } from '../hooks/useSubmit'
import { fieldErrors } from '../utils/errors'

const FIELDS = ['name', 'email', 'password', 'city', 'diet', 'allergens', 'default_budget']

export default function RegisterPage() {
  const { user, register } = useAuth()
  const returnPath = useReturnPath()
  const { state } = useLocation()
  const [account, setAccount] = useState({ name: '', email: '', password: '', city: '' })
  const [preferences, setPreferences] = useState(NO_PREFERENCES)
  const { busy, error, submit } = useSubmit(() =>
    register({
      name: account.name.trim(),
      email: account.email.trim(),
      password: account.password,
      // Anything left empty is not sent: it stays "not set".
      city: account.city || undefined,
      diet: preferences.diet || undefined,
      allergens: allergenWords(preferences),
      default_budget: budgetValue(preferences) ?? undefined,
    }),
  )
  const errors = fieldErrors(error)

  if (user) return <Navigate to={returnPath} replace />

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void submit()
  }

  return (
    <AuthPage
      title="Create an account"
      intro={
        <>
          Already have one?{' '}
          <Link component={RouterLink} to="/login" state={state}>
            Log in
          </Link>
        </>
      }
    >
      <Stack component="form" spacing={2.5} onSubmit={onSubmit}>
        <TextField
          required
          autoFocus
          name="name"
          label="Name"
          autoComplete="name"
          value={account.name}
          onChange={(event) => setAccount({ ...account, name: event.target.value })}
          error={'name' in errors}
          helperText={errors.name}
        />
        <TextField
          required
          type="email"
          name="email"
          label="Email"
          autoComplete="email"
          value={account.email}
          onChange={(event) => setAccount({ ...account, email: event.target.value })}
          error={'email' in errors}
          helperText={errors.email}
        />
        <PasswordField
          required
          name="password"
          label="Password"
          autoComplete="new-password"
          value={account.password}
          onChange={(event) => setAccount({ ...account, password: event.target.value })}
          error={'password' in errors}
          helperText={errors.password ?? 'At least 8 characters, and not a common password.'}
        />
        <CitySelect
          required
          value={account.city}
          onChange={(city) => setAccount({ ...account, city })}
          error={errors.city}
          hint="Restaurants deliver within their own city. You can add your street later."
        />
        <Typography variant="h3" component="h2" sx={{ pt: 1.5 }}>
          Your food rules
        </Typography>
        <Typography color="textSecondary">
          Optional. Every search, cart and suggestion follows them, and you can change them any
          time.
        </Typography>
        <PreferenceFields value={preferences} onChange={setPreferences} error={error} />
        <FormError error={error} fields={FIELDS} />
        <Button type="submit" size="large" variant="contained" loading={busy}>
          Create account
        </Button>
      </Stack>
    </AuthPage>
  )
}
