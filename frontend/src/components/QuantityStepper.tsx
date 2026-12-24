import AddIcon from '@mui/icons-material/Add'
import DeleteIcon from '@mui/icons-material/DeleteOutlined'
import RemoveIcon from '@mui/icons-material/Remove'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'

const MAX_QUANTITY = 50 // the backend's limit for one line

interface QuantityStepperProps {
  /** Used in the button labels, e.g. "One more Masala Dosa". */
  name: string
  quantity: number
  disabled: boolean
  onChange: (quantity: number) => void
  onRemove: () => void
}

/** − 2 +. At 1, the left button removes the line. */
export default function QuantityStepper({
  name,
  quantity,
  disabled,
  onChange,
  onRemove,
}: QuantityStepperProps) {
  const last = quantity <= 1
  return (
    <Box
      role="group"
      aria-label={`Quantity of ${name}`}
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        border: 1,
        borderColor: 'primary.main',
        borderRadius: 2.5,
        color: 'primary.main',
      }}
    >
      <IconButton
        color="inherit"
        size="small"
        disabled={disabled}
        aria-label={last ? `Remove ${name}` : `One less ${name}`}
        onClick={() => (last ? onRemove() : onChange(quantity - 1))}
        sx={{ p: 0.875 }}
      >
        {last ? <DeleteIcon fontSize="small" /> : <RemoveIcon fontSize="small" />}
      </IconButton>
      <Box
        component="span"
        aria-live="polite"
        className="numbers"
        sx={{ minWidth: 24, textAlign: 'center', fontWeight: 680, color: 'text.primary' }}
      >
        {quantity}
      </Box>
      <IconButton
        color="inherit"
        size="small"
        disabled={disabled || quantity >= MAX_QUANTITY}
        aria-label={`One more ${name}`}
        onClick={() => onChange(quantity + 1)}
        sx={{ p: 0.875 }}
      >
        <AddIcon fontSize="small" />
      </IconButton>
    </Box>
  )
}
