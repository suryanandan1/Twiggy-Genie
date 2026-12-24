import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { memo } from 'react'
import { Link as RouterLink } from 'react-router'

import { formatInr, formatIstTime, plural } from '../../utils/format'
import { type Part, PRESSED, type Turn } from './chat'
import RichText from './RichText'
import ToolTrace from './ToolTrace'

const BUTTON_WORDS: Record<string, string> = {
  [PRESSED.approve]: 'Confirmed',
  [PRESSED.decline]: 'Not now',
}

interface TurnViewProps {
  turn: Turn
  /** The order card is on screen, so its written version is left out. */
  hidePreview: boolean
  /** Given only for the last message, and only while nothing else runs. */
  onRetry?: () => void
}

/** One message of the user and the genie's reply. Earlier turns never re-render. */
export default memo(function TurnView({ turn, hidePreview, onRetry }: TurnViewProps) {
  const spoke = turn.parts.some((part) => part.kind === 'text' && part.text !== '')
  return (
    <Stack spacing={1.5}>
      <Box
        sx={{
          alignSelf: 'flex-end',
          maxWidth: '85%',
          px: 2,
          py: 1.25,
          borderRadius: '16px 16px 4px 16px',
          bgcolor: 'primary.main',
          color: 'primary.contrastText',
          whiteSpace: 'pre-wrap',
        }}
      >
        {BUTTON_WORDS[turn.said] ?? turn.said}
      </Box>
      <Stack spacing={1.5} sx={{ maxWidth: { sm: '92%' } }}>
        {turn.parts.map((part, index) => (
          <PartView key={index} part={part} hidePreview={hidePreview} problem={!!turn.problem} />
        ))}
        {turn.problem ? (
          <Box>
            {spoke ? null : <Typography color="error">{turn.problem.message}</Typography>}
            {turn.problem.canRetry && onRetry ? (
              <Button variant="outlined" size="small" onClick={onRetry} sx={{ mt: 1 }}>
                Try again
              </Button>
            ) : null}
          </Box>
        ) : null}
      </Stack>
    </Stack>
  )
})

function PartView({
  part,
  hidePreview,
  problem,
}: {
  part: Part
  hidePreview: boolean
  problem: boolean
}) {
  switch (part.kind) {
    case 'tools':
      return <ToolTrace steps={part.steps} />
    case 'order':
      return <OrderPart part={part} />
    case 'text':
      if (part.text === '' || (part.preview && hidePreview)) return null
      return (
        <Box
          sx={{
            alignSelf: 'flex-start',
            px: 2,
            py: 1.25,
            borderRadius: '16px 16px 16px 4px',
            border: 1,
            borderColor: problem ? 'error.main' : 'genie.border',
            bgcolor: 'genie.background',
          }}
        >
          <RichText text={part.text} />
        </Box>
      )
  }
}

function OrderPart({ part }: { part: Extract<Part, { kind: 'order' }> }) {
  const { reference, order } = part
  return (
    <Box
      sx={{
        p: 2,
        borderRadius: 3,
        border: 1,
        borderColor: 'success.main',
        bgcolor: 'primary.light',
      }}
    >
      <Typography variant="h4" component="h3">
        Order {reference} is placed
      </Typography>
      {order ? (
        <Typography variant="body2" sx={{ mt: 0.5 }}>
          {plural(order.item_count, 'item')} from {order.restaurant}, {formatInr(order.total)}.
          Expected at {formatIstTime(order.estimated_delivery_at)}.
        </Typography>
      ) : null}
      <Button
        variant="contained"
        component={RouterLink}
        to={`/orders/${reference}`}
        sx={{ mt: 1.5 }}
      >
        Track order
      </Button>
    </Box>
  )
}
