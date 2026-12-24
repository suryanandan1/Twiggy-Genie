import SearchIcon from '@mui/icons-material/Search'
import Button from '@mui/material/Button'
import InputAdornment from '@mui/material/InputAdornment'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import { type FormEvent, useRef, useState } from 'react'

interface SearchBoxProps {
  label: string
  /** The words of the current search. */
  value: string
  onSearch: (words: string) => void
}

/** Searches when submitted (Enter or the button), not on every key. */
export default function SearchBox({ label, value, onSearch }: SearchBoxProps) {
  const input = useRef<HTMLInputElement>(null)
  const [text, setText] = useState(value)
  const [applied, setApplied] = useState(value)
  // The search changed elsewhere, e.g. with the Back button.
  if (applied !== value) {
    setApplied(value)
    setText(value)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const words = text.trim()
    onSearch(words)
    if (!words) input.current?.focus() // nothing to search for yet: show where to type
  }

  return (
    <Stack
      component="form"
      role="search"
      direction="row"
      spacing={1}
      onSubmit={submit}
      sx={{ flexGrow: 1 }}
    >
      <TextField
        size="small"
        type="search"
        inputRef={input}
        placeholder={label}
        value={text}
        onChange={(event) => {
          setText(event.target.value)
          // The field's own "x" button empties it: show everything again.
          if (event.target.value === '' && value !== '') onSearch('')
        }}
        slotProps={{
          htmlInput: { 'aria-label': label, maxLength: 100 },
          input: {
            startAdornment: (
              <InputAdornment position="start">
                <SearchIcon />
              </InputAdornment>
            ),
          },
        }}
      />
      <Button type="submit" variant="contained">
        Search
      </Button>
    </Stack>
  )
}
