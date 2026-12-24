import Box from '@mui/material/Box'

/** The brand mark: a curry-leaf sprig rising from a lamp, as a genie would. */
export function LogoMark({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <rect width="48" height="48" rx="13" fill="#1b6b46" />
      <g fill="none" stroke="#cfe9d8" strokeWidth="2" strokeLinecap="round">
        <path d="M22 32c0-7-4-9-1-15 1.5-3 3.5-5 4-9" />
      </g>
      <g fill="#8fdcb0">
        <ellipse cx="15.5" cy="25" rx="5" ry="2.6" transform="rotate(24 15.5 25)" />
        <ellipse cx="25.5" cy="22.5" rx="5" ry="2.6" transform="rotate(-32 25.5 22.5)" />
        <ellipse cx="15.5" cy="16.5" rx="4.6" ry="2.4" transform="rotate(30 15.5 16.5)" />
        <ellipse cx="28.5" cy="14" rx="4.6" ry="2.4" transform="rotate(-28 28.5 14)" />
        <ellipse cx="25.5" cy="7" rx="2.2" ry="4" transform="rotate(16 25.5 7)" />
      </g>
      <path
        d="M10 31h23c3 0 5-1.5 7.5-4.5-.5 6-4.5 8.5-8.5 9-1.5 3.5-5.5 5.5-10 5.5-6.5 0-11.5-4-12-10z"
        fill="#f0ae1b"
      />
    </svg>
  )
}

export default function Logo() {
  return (
    <Box
      component="span"
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 1.25, whiteSpace: 'nowrap' }}
    >
      <LogoMark />
      <Box
        component="span"
        sx={{ fontWeight: 760, fontStretch: '112%', fontSize: '1.25rem', letterSpacing: '-0.01em' }}
      >
        Twiggy Genie
      </Box>
    </Box>
  )
}
