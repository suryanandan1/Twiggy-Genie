import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { Link as RouterLink } from 'react-router'

import type { ConfirmationRequest } from '../../types/agent'
import { formatInr, formatIstTime } from '../../utils/format'
import Totals from '../cart/Totals'
import SecondApproval from '../orders/SecondApproval'

interface ApprovalCardProps {
  request: ConfirmationRequest
  /** The cart was changed after this preview was made. */
  outdated: boolean
  busy: boolean
  onAnswer: (decision: 'approve' | 'decline') => void
}

/** The genie's order preview. Nothing is ordered until the user presses the button. */
export default function ApprovalCard({ request, outdated, busy, onAnswer }: ApprovalCardProps) {
  const second = request.step === 'high_value'
  return (
    <Box
      component="section"
      aria-label="Order preview"
      sx={{
        p: 2.5,
        borderRadius: 3,
        border: 2,
        borderColor: 'secondary.main',
        bgcolor: 'background.paper',
      }}
    >
      <Typography variant="h3" component="h2">
        {second ? 'Confirm the amount once more' : `Your order from ${request.restaurant}`}
      </Typography>
      {second ? (
        <Typography color="textSecondary" sx={{ mt: 0.5, mb: 1.5 }}>
          Orders above ₹2,000 need a second approval. {request.restaurant},{' '}
          {formatInr(request.total)} in total.
        </Typography>
      ) : (
        <>
          <Box component="ul" sx={{ listStyle: 'none', p: 0, my: 1.5 }}>
            {request.items.map((item, index) => (
              <Box
                component="li"
                key={index}
                sx={{ display: 'flex', justifyContent: 'space-between', gap: 2, py: 0.25 }}
              >
                <span>
                  {item.quantity} × {item.name}
                </span>
                <span className="numbers">{formatInr(item.line_total)}</span>
              </Box>
            ))}
          </Box>
          <Totals pricing={request} />
          <Typography variant="body2" color="textSecondary" sx={{ my: 1.5 }}>
            To {request.address}, in about {request.eta_minutes} min (
            {formatIstTime(request.estimated_delivery_at)}). Valid until{' '}
            {formatIstTime(request.expires_at)}.
          </Typography>
        </>
      )}
      {outdated ? (
        <Alert
          severity="info"
          action={
            <Button color="inherit" component={RouterLink} to="/checkout">
              Review order
            </Button>
          }
        >
          Your cart changed after this preview, so it cannot be ordered as shown.
        </Alert>
      ) : (
        <Stack
          direction="row"
          useFlexGap
          spacing={1.5}
          sx={{ flexWrap: 'wrap', alignItems: 'flex-end' }}
        >
          {second ? (
            <SecondApproval
              total={request.total}
              busy={busy}
              onConfirm={() => onAnswer('approve')}
            />
          ) : (
            <Button
              size="large"
              variant="contained"
              color="secondary"
              loading={busy}
              onClick={() => onAnswer('approve')}
            >
              {request.requires_second_approval
                ? 'Confirm, step 1 of 2'
                : `Place order for ${formatInr(request.total)}`}
            </Button>
          )}
          <Button size="large" disabled={busy} onClick={() => onAnswer('decline')}>
            Not now
          </Button>
        </Stack>
      )}
    </Box>
  )
}
