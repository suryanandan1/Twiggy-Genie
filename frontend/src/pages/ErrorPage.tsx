import Button from '@mui/material/Button'
import Container from '@mui/material/Container'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { isRouteErrorResponse, Link as RouterLink, useRouteError } from 'react-router'

/** Shown for unknown URLs (404) and for unexpected errors while rendering a page. */
export default function ErrorPage() {
  const error = useRouteError()
  const notFound = isRouteErrorResponse(error) && error.status === 404

  return (
    <Container maxWidth="sm" sx={{ py: 10 }}>
      <Stack spacing={2} sx={{ alignItems: 'flex-start' }}>
        <Typography variant="h4" component="h1">
          {notFound ? 'Page not found' : 'Something went wrong'}
        </Typography>
        <Typography color="text.secondary">
          {notFound
            ? 'The page you are looking for does not exist.'
            : 'An unexpected error occurred. Please try again.'}
        </Typography>
        <Button variant="contained" component={RouterLink} to="/">
          Back to home
        </Button>
      </Stack>
    </Container>
  )
}
