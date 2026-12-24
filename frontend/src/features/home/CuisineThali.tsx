import Box from '@mui/material/Box'
import { Link as RouterLink } from 'react-router'

import { fetchCuisines } from '../../api/catalog'
import Katori, { STEEL } from '../../components/Katori'
import { useProfile } from '../../context/profile'
import { useResource } from '../../hooks/useResource'

/**
 * A steel thali with one bowl per cuisine that the server knows. Each bowl is
 * a link to the restaurants cooking it.
 */
export default function CuisineThali() {
  const { profile } = useProfile()
  const city = profile?.city ?? undefined
  const { data } = useResource(`cuisines:${city ?? ''}`, (signal) => fetchCuisines(city, signal), {
    keepPrevious: true,
  })
  const cuisines = data?.items.slice(0, 9) ?? []
  // The ring of bowls has to fit: more bowls, smaller bowls.
  const bowl = Math.min(25, 176 / Math.max(cuisines.length, 1))

  return (
    <Box
      component="nav"
      aria-label="Cuisines"
      sx={{
        position: 'relative',
        width: '100%',
        maxWidth: 460,
        aspectRatio: '1',
        mx: 'auto',
        borderRadius: '50%',
        p: '3.5%',
        background: STEEL,
        boxShadow: '0 18px 40px -18px rgba(8, 24, 15, 0.55)',
      }}
    >
      <Box
        sx={{
          height: '100%',
          borderRadius: '50%',
          background: 'radial-gradient(circle at 38% 30%, #eef3f0, #cdd6d1 62%, #b4c0b9)',
          boxShadow: 'inset 0 3px 12px rgba(8, 24, 15, 0.35)',
        }}
      />
      {/* The middle of a thali is for the rice. */}
      <Box sx={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center' }}>
        <Box
          aria-hidden="true"
          sx={{
            width: '25%',
            aspectRatio: '1',
            borderRadius: '48% 52% 55% 45% / 52% 46% 54% 48%',
            background:
              'radial-gradient(circle at 40% 32%, #ffffff, #f4efe0 58%, #dcd3ba 82%, #c3b896)',
            boxShadow: '0 5px 10px rgba(8, 24, 15, 0.3)',
          }}
        />
      </Box>
      {cuisines.map(({ name }, index) => {
        const angle = (index / cuisines.length) * 2 * Math.PI - Math.PI / 2
        return (
          <Box
            key={name}
            component={RouterLink}
            to={`/restaurants?cuisine=${encodeURIComponent(name)}`}
            sx={{
              position: 'absolute',
              left: `${50 + 32.5 * Math.cos(angle)}%`,
              top: `${50 + 32.5 * Math.sin(angle)}%`,
              width: `${bowl}%`,
              transform: 'translate(-50%, -50%)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              borderRadius: 3,
              textDecoration: 'none',
              transition: 'transform 140ms',
              '&:hover': { transform: 'translate(-50%, -50%) scale(1.07)' },
              '&:focus-visible': { outline: '3px solid #124c31', outlineOffset: 3 },
            }}
          >
            <Katori food={name} size="100%" />
            <Box
              component="span"
              sx={{
                mt: '-16%',
                px: 1,
                borderRadius: 5,
                bgcolor: '#14211a',
                color: '#ffffff',
                fontSize: { xs: '0.75rem', sm: '0.8125rem' },
                fontWeight: 620,
                lineHeight: 1.75,
                whiteSpace: 'nowrap',
              }}
            >
              {name}
            </Box>
          </Box>
        )
      })}
    </Box>
  )
}
