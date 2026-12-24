import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import Snackbar from '@mui/material/Snackbar'
import { type ReactNode, useCallback, useState } from 'react'
import { Link as RouterLink } from 'react-router'

import { NotificationContext, type NoticeOptions, type Notify } from './notifications'

interface Notice extends NoticeOptions {
  id: number
  message: string
}

/** Short messages at the bottom of the screen, one at a time. */
export default function NotificationProvider({ children }: { children: ReactNode }) {
  const [queue, setQueue] = useState<Notice[]>([])
  const current = queue.at(0)

  const notify = useCallback<Notify>((message, options) => {
    setQueue((waiting) => {
      const notice = { id: (waiting.at(-1)?.id ?? 0) + 1, message, ...options }
      // Saying the same thing twice in a row helps nobody: keep the newest.
      return waiting.at(-1)?.message === message
        ? [...waiting.slice(0, -1), notice]
        : [...waiting, notice]
    })
  }, [])

  const close = () => setQueue((waiting) => waiting.slice(1))

  return (
    <NotificationContext value={notify}>
      {children}
      {current ? (
        <Snackbar
          key={current.id}
          open
          autoHideDuration={current.severity === 'error' ? 9000 : 5000}
          onClose={(_event, reason) => {
            if (reason !== 'clickaway') close()
          }}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
          // Above the bottom navigation on phones.
          sx={{ bottom: { xs: 84, md: 24 } }}
        >
          <Alert
            severity={current.severity ?? 'success'}
            variant="filled"
            onClose={close}
            sx={{ alignItems: 'center', maxWidth: 560 }}
            action={
              current.action ? (
                <Button
                  color="inherit"
                  size="small"
                  component={RouterLink}
                  to={current.action.to}
                  onClick={close}
                >
                  {current.action.label}
                </Button>
              ) : undefined
            }
          >
            {current.message}
          </Alert>
        </Snackbar>
      ) : null}
    </NotificationContext>
  )
}
