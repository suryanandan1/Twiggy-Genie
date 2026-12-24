import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogActions from '@mui/material/DialogActions'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import Typography from '@mui/material/Typography'
import { type FormEvent, useState } from 'react'

import MoneyField from '../../components/MoneyField'
import { budgetReason, suggestedBudget } from '../../utils/budget'
import { formatInr } from '../../utils/format'

interface BudgetDialogProps {
  /** The server's explanation, with the total and the budget. */
  message: string
  busy: boolean
  onAllow: (maxTotal: number) => void
  onCancel: () => void
}

/**
 * The budget is a hard limit on the server. Going above it for one order needs
 * an amount that the user approves here, and nothing else raises it.
 */
export default function BudgetDialog({ message, busy, onAllow, onCancel }: BudgetDialogProps) {
  const [amount, setAmount] = useState(() => String(suggestedBudget(message) ?? ''))
  const value = Number(amount)
  const valid = value > 0 && value <= 100_000

  function submit(event: FormEvent) {
    event.preventDefault()
    if (valid && !busy) onAllow(value)
  }

  return (
    <Dialog open onClose={busy ? undefined : onCancel} aria-labelledby="budget-title" fullWidth>
      <form onSubmit={submit} noValidate>
        <DialogTitle id="budget-title">This goes above your budget</DialogTitle>
        <DialogContent>
          <Typography sx={{ mb: 2.5 }}>{budgetReason(message)}</Typography>
          <MoneyField
            autoFocus
            label="Highest total for this order"
            value={amount}
            onChange={setAmount}
            error={amount !== '' && !valid}
            helperText="Counts for this order only. Your usual budget stays as it is."
          />
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={onCancel} disabled={busy}>
            Keep my budget
          </Button>
          <Button type="submit" variant="contained" disabled={!valid} loading={busy}>
            {valid ? `Allow up to ${formatInr(value)}` : 'Allow'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
