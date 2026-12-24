import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import CircularProgress from '@mui/material/CircularProgress'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { useEffect, useState } from 'react'

import { useCart } from '../../context/cart'
import type { ConfirmationRequest } from '../../types/agent'
import type { Cart } from '../../types/cart'
import ApprovalCard from './ApprovalCard'
import type { Chat } from './chat'
import { limitWords } from './suggestions'
import TurnView from './TurnView'

interface ChatLogProps {
  chat: Chat
  onSend: (message: string) => void
  onRetry: () => void
  onAnswer: (decision: 'approve' | 'decline') => void
}

export default function ChatLog({ chat, onSend, onRetry, onAnswer }: ChatLogProps) {
  const { cart } = useCart()
  const { turns, confirmation, options } = chat
  const idle = chat.phase === 'idle'
  const limits = limitWords(chat.limits)
  return (
    <Stack spacing={3}>
      <Stack spacing={3} role="log" aria-label="Chat" aria-busy={!idle}>
        {turns.map((turn, index) => {
          const last = index === turns.length - 1
          return (
            <TurnView
              key={index}
              turn={turn}
              hidePreview={last && confirmation !== null}
              onRetry={last && idle ? onRetry : undefined}
            />
          )
        })}
      </Stack>
      {idle ? null : <Working reconnecting={chat.phase === 'reconnecting'} />}
      {confirmation ? (
        <ApprovalCard
          // Another preview or step starts with an unticked box.
          key={confirmation.preview_ref + confirmation.step}
          request={confirmation}
          outdated={idle && isOutdated(confirmation, cart)}
          busy={!idle}
          onAnswer={onAnswer}
        />
      ) : null}
      {idle && options.length > 0 ? (
        <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
          {options.map((option) => (
            <Button key={option} variant="outlined" onClick={() => onSend(option)}>
              {option}
            </Button>
          ))}
        </Stack>
      ) : null}
      {limits.length > 0 ? (
        <Stack
          direction="row"
          useFlexGap
          spacing={1}
          sx={{ flexWrap: 'wrap', alignItems: 'center' }}
        >
          <Typography variant="body2" color="textSecondary">
            In this chat:
          </Typography>
          {limits.map((limit) => (
            <Chip key={limit} size="small" label={limit} />
          ))}
        </Stack>
      ) : null}
    </Stack>
  )
}

/**
 * Was the cart changed after the preview, e.g. in the cart panel? The server
 * would notice and refuse; this only saves the user from a pointless click.
 */
function isOutdated(preview: ConfirmationRequest, cart: Cart | null): boolean {
  if (!cart) return false
  const portions = preview.items.reduce((sum, item) => sum + item.quantity, 0)
  return cart.pricing.total !== preview.total || cart.item_count !== portions
}

const LONG_WAIT_MS = 12_000

function Working({ reconnecting }: { reconnecting: boolean }) {
  const [long, setLong] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG_WAIT_MS)
    return () => clearTimeout(timer)
  }, [])
  return (
    <Stack direction="row" spacing={1.5} role="status" sx={{ alignItems: 'center' }}>
      <CircularProgress size={18} aria-hidden="true" />
      <Box component="span" sx={{ color: 'text.secondary' }}>
        {reconnecting
          ? 'The connection dropped. The genie is still working, waiting for the reply…'
          : long
            ? 'Still working. A reply can take up to a minute.'
            : 'The genie is working…'}
      </Box>
    </Stack>
  )
}
