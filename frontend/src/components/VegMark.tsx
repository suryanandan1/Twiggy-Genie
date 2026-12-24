import Box from '@mui/material/Box'

import type { VegType } from '../types/catalog'
import { VEG_TYPE_LABELS } from '../utils/food'

/** The mark printed on Indian food: a dot for veg and egg, a triangle for non-veg. */
export default function VegMark({ type }: { type: VegType | null }) {
  const label = type ? VEG_TYPE_LABELS[type] : 'Veg or non-veg not declared'
  return (
    <Box
      component="svg"
      viewBox="0 0 16 16"
      role="img"
      aria-label={label}
      sx={{
        width: 16,
        height: 16,
        flexShrink: 0,
        color: type ? `mark.${type}` : 'text.secondary',
      }}
    >
      <title>{label}</title>
      <rect
        x="1"
        y="1"
        width="14"
        height="14"
        rx="2.5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      {type === 'nonveg' ? <path d="M8 4.2l4 7H4z" fill="currentColor" /> : null}
      {type === 'veg' || type === 'egg' ? (
        <circle cx="8" cy="8" r="3.4" fill="currentColor" />
      ) : null}
      {type === null ? <path d="M5 8h6" stroke="currentColor" strokeWidth="1.6" /> : null}
    </Box>
  )
}
