import Alert from '@mui/material/Alert'

import { errorMessage, fieldErrors } from '../utils/errors'

/** Why a form was refused. `fields`: the inputs that show their own errors. */
export default function FormError({ error, fields }: { error: unknown; fields: string[] }) {
  if (!error) return null
  const errors = Object.entries(fieldErrors(error))
  const elsewhere = errors.filter(([field]) => !fields.includes(field))
  const text =
    errors.length === 0
      ? errorMessage(error)
      : elsewhere.length === 0
        ? 'Please check the marked fields.'
        : elsewhere.map(([, message]) => message).join(' ')
  return <Alert severity="error">{text}</Alert>
}
