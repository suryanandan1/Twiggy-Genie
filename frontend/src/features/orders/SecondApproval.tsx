import Button from '@mui/material/Button'
import Checkbox from '@mui/material/Checkbox'
import FormControlLabel from '@mui/material/FormControlLabel'
import Stack from '@mui/material/Stack'
import { useState } from 'react'

import { formatInr } from '../../utils/format'

interface SecondApprovalProps {
  total: number
  busy: boolean
  onConfirm: () => void
}

/**
 * The extra approval above ₹2,000, used by the checkout and by the chat. It
 * needs two separate acts (tick, then press), so a double click on the first
 * button can never get through it.
 */
export default function SecondApproval({ total, busy, onConfirm }: SecondApprovalProps) {
  const [agreed, setAgreed] = useState(false)
  return (
    <Stack spacing={1.5} sx={{ alignItems: 'flex-start' }}>
      <FormControlLabel
        control={
          <Checkbox checked={agreed} onChange={(event) => setAgreed(event.target.checked)} />
        }
        label={`Yes, I want to order for ${formatInr(total)}`}
      />
      <Button
        size="large"
        variant="contained"
        color="secondary"
        disabled={!agreed}
        loading={busy}
        onClick={onConfirm}
      >
        Place order for {formatInr(total)}
      </Button>
    </Stack>
  )
}
