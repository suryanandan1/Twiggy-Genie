import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import { Link as RouterLink } from 'react-router'

import EmptyState from '../components/EmptyState'

/** Shown for unknown addresses and, with `failed`, when a page cannot load or render. */
export default function ErrorPage({ failed = false }: { failed?: boolean }) {
  return (
    <Box sx={{ width: '100%', maxWidth: 720, mx: 'auto', p: failed ? 3 : 0 }}>
      <title>{`${failed ? 'Something went wrong' : 'Page not found'} · Twiggy Genie`}</title>
      <EmptyState
        isPage
        title={failed ? 'Something went wrong' : 'Page not found'}
        action={
          failed ? (
            // A full reload also fetches the app again, in case it was updated.
            <Button variant="contained" onClick={() => window.location.assign('/')}>
              Back to home
            </Button>
          ) : (
            <Button variant="contained" component={RouterLink} to="/">
              Back to home
            </Button>
          )
        }
      >
        {failed
          ? 'The page could not be shown. Your cart and orders are safe on the server.'
          : 'The page you are looking for does not exist.'}
      </EmptyState>
    </Box>
  )
}
