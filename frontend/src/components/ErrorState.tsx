import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'

import { errorMessage } from '../utils/errors'

/** A failed load, with the reason and a way to try again. */
export default function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <Alert
      severity="error"
      variant="outlined"
      action={
        <Button color="inherit" onClick={onRetry}>
          Try again
        </Button>
      }
    >
      {errorMessage(error)}
    </Alert>
  )
}
