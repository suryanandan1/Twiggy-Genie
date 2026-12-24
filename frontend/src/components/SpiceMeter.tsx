import Box from '@mui/material/Box'

const HEAT = ['#e0b32a', '#e39a26', '#e07a24', '#d4571f', '#bd3417']

/** Five small bars that fill up with the heat of the dish. */
export default function SpiceMeter({ level }: { level: number }) {
  return (
    <Box
      component="span"
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, whiteSpace: 'nowrap' }}
    >
      {level === 0 ? 'Not spicy' : `Spice ${level}/5`}
      <Box
        component="span"
        aria-hidden="true"
        sx={{ display: { xs: 'none', sm: 'inline-flex' }, gap: '2px' }}
      >
        {HEAT.map((color, index) => (
          <Box
            key={color}
            component="span"
            sx={{
              width: 5,
              height: 12,
              borderRadius: '2px',
              bgcolor: index < level ? color : 'divider',
            }}
          />
        ))}
      </Box>
    </Box>
  )
}
