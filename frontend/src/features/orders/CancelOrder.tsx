import Button from '@mui/material/Button'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { useState } from 'react'

import { cancelOrder } from '../../api/orders'
import ConfirmDialog from '../../components/ConfirmDialog'
import { useNotify } from '../../context/notifications'
import { useSubmit } from '../../hooks/useSubmit'
import type { Order } from '../../types/order'
import { errorMessage } from '../../utils/errors'
import { formatIstTime } from '../../utils/format'

/** Possible only until the restaurant starts cooking; the server decides. */
export default function CancelOrder({ order, onDone }: { order: Order; onDone: () => void }) {
  const notify = useNotify()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [key] = useState(() => crypto.randomUUID())
  const { busy, submit } = useSubmit(async () => {
    try {
      await cancelOrder(order.reference, reason.trim() || undefined, key)
      notify(`Order ${order.reference} is cancelled`)
    } catch (cause) {
      notify(errorMessage(cause), { severity: 'error' })
    }
    setOpen(false)
    onDone()
  })

  return (
    <>
      <Button variant="outlined" color="error" onClick={() => setOpen(true)}>
        Cancel order
      </Button>
      {order.cancellable_until ? (
        <Typography variant="body2" color="textSecondary">
          Possible until about {formatIstTime(order.cancellable_until)}, when cooking starts.
        </Typography>
      ) : null}
      {open ? (
        <ConfirmDialog
          title="Cancel this order?"
          confirmLabel="Cancel order"
          cancelLabel="Keep the order"
          danger
          busy={busy}
          onCancel={() => setOpen(false)}
          onConfirm={() => void submit()}
        >
          <Typography sx={{ mb: 2 }}>
            {order.restaurant.name} will not prepare it. This cannot be undone.
          </Typography>
          <TextField
            label="Reason (optional)"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            slotProps={{ htmlInput: { maxLength: 200 } }}
          />
        </ConfirmDialog>
      ) : null}
    </>
  )
}
