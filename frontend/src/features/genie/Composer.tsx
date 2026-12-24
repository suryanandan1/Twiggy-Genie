import SendIcon from '@mui/icons-material/ArrowUpward'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import TextField from '@mui/material/TextField'
import { type FormEvent, type KeyboardEvent, useState } from 'react'

const MAX_LENGTH = 1000 // the backend's limit

interface ComposerProps {
  label: string
  /** The genie is answering: typing is fine, sending has to wait. */
  waiting: boolean
  initialText?: string
  autoFocus?: boolean
  onSend: (message: string) => void
}

/** Where the user writes. Enter sends, Shift+Enter starts a new line. */
export default function Composer({
  label,
  waiting,
  initialText = '',
  autoFocus,
  onSend,
}: ComposerProps) {
  const [text, setText] = useState(initialText)
  const message = text.trim()

  function send(event: FormEvent | KeyboardEvent) {
    event.preventDefault()
    if (!message || waiting) return
    onSend(message)
    setText('')
  }

  return (
    <Box component="form" onSubmit={send} sx={{ position: 'relative' }}>
      <TextField
        multiline
        maxRows={6}
        autoFocus={autoFocus}
        placeholder={label}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          // While a Hindi or other input method is composing, Enter picks a word.
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            send(event)
          }
        }}
        slotProps={{ htmlInput: { 'aria-label': label, maxLength: MAX_LENGTH } }}
        sx={{
          '& .MuiOutlinedInput-root': {
            pr: 7.5,
            minHeight: 60,
            borderRadius: 4,
            bgcolor: 'background.paper',
          },
        }}
      />
      <IconButton
        type="submit"
        aria-label="Send"
        disabled={!message || waiting}
        sx={{
          position: 'absolute',
          right: 9,
          bottom: 9,
          width: 42,
          height: 42,
          borderRadius: 3,
          bgcolor: 'secondary.main',
          color: 'secondary.contrastText',
          '&:hover': { bgcolor: 'secondary.dark' },
          '&.Mui-disabled': { bgcolor: 'action.disabledBackground' },
        }}
      >
        <SendIcon />
      </IconButton>
    </Box>
  )
}
