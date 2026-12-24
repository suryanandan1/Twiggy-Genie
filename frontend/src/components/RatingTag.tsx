import StarIcon from '@mui/icons-material/StarRounded'
import Box from '@mui/material/Box'

export default function RatingTag({ rating }: { rating: number }) {
  return (
    <Box
      component="span"
      role="img"
      aria-label={`Rated ${rating.toFixed(1)} of 5`}
      className="numbers"
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 0.25,
        px: 0.75,
        borderRadius: 1,
        bgcolor: 'primary.light',
        color: 'text.primary',
        fontSize: '0.875rem',
        fontWeight: 640,
        lineHeight: 1.7,
      }}
    >
      {rating.toFixed(1)}
      <StarIcon sx={{ fontSize: 15, color: 'primary.main' }} />
    </Box>
  )
}
