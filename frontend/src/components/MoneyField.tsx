import InputAdornment from '@mui/material/InputAdornment'
import TextField, { type TextFieldProps } from '@mui/material/TextField'

type MoneyFieldProps = Omit<TextFieldProps, 'value' | 'onChange' | 'slotProps'> & {
  value: string
  onChange: (value: string) => void
}

/** Rupees. Takes only keys that keep it a valid amount, so it can never hold "12a". */
export default function MoneyField({ value, onChange, ...props }: MoneyFieldProps) {
  return (
    <TextField
      {...props}
      value={value}
      onChange={(event) => {
        const text = event.target.value.replace(/[₹,\s]/g, '') // a pasted "₹1,500"
        if (/^(\d{1,6}(\.\d{0,2})?)?$/.test(text)) onChange(text)
      }}
      slotProps={{
        htmlInput: { inputMode: 'decimal' },
        input: { startAdornment: <InputAdornment position="start">₹</InputAdornment> },
      }}
    />
  )
}
