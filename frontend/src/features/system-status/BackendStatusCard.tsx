import RefreshIcon from '@mui/icons-material/Refresh'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Card from '@mui/material/Card'
import CardContent from '@mui/material/CardContent'
import Chip from '@mui/material/Chip'
import CircularProgress from '@mui/material/CircularProgress'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import { type BackendStatus, useBackendStatus } from '../../hooks/useBackendStatus'
import { formatIstTime } from '../../utils/format'

function describe(status: BackendStatus): {
  label: string
  color: 'default' | 'success' | 'warning' | 'error'
  detail: string
} {
  switch (status.kind) {
    case 'checking':
      return { label: 'Checking…', color: 'default', detail: 'Contacting the backend.' }
    case 'ready':
      return {
        label: 'Backend ready',
        color: 'success',
        detail: `Version ${status.version} · checked at ${formatIstTime(status.checkedAt)}`,
      }
    case 'degraded': {
      const failing = Object.entries(status.checks)
        .filter(([, result]) => result !== 'ok')
        .map(([name]) => name)
      return {
        label: failing.includes('database') ? 'Database unavailable' : 'Backend degraded',
        color: 'warning',
        detail: `Failing: ${failing.join(', ')} · checked at ${formatIstTime(status.checkedAt)}`,
      }
    }
    case 'offline':
      return {
        label: 'Backend offline',
        color: 'error',
        detail: `${status.message} · checked at ${formatIstTime(status.checkedAt)}`,
      }
  }
}

export default function BackendStatusCard() {
  const { status, recheck } = useBackendStatus()
  const { label, color, detail } = describe(status)
  const checking = status.kind === 'checking'

  return (
    <Card variant="outlined">
      <CardContent>
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          sx={{ alignItems: { xs: 'flex-start', sm: 'center' }, justifyContent: 'space-between' }}
        >
          <Box>
            <Typography variant="overline" color="text.secondary">
              System status
            </Typography>
            {/* aria-live: screen readers announce the status when it changes. */}
            <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }} aria-live="polite">
              {checking ? <CircularProgress size={18} aria-label="Checking" /> : null}
              <Chip label={label} color={color} size="small" />
            </Stack>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {detail}
            </Typography>
          </Box>
          <Button
            variant="outlined"
            startIcon={<RefreshIcon />}
            onClick={recheck}
            disabled={checking}
          >
            Check again
          </Button>
        </Stack>
      </CardContent>
    </Card>
  )
}
