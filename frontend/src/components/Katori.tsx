import Box from '@mui/material/Box'
import type { ReactNode } from 'react'

/**
 * A katori: the small steel bowl on an Indian thali, seen from above.
 *
 * The dataset has no photos, and stock photos would show food that nobody
 * sells here. So each cuisine and dish gets a drawn bowl instead, chosen by
 * words in its name. It is decoration only and hidden from screen readers.
 */
export const STEEL =
  'conic-gradient(from 215deg, #f6f9f7, #a9b4ad, #eef3f0, #94a099, #dfe6e2, #a9b4ad, #f6f9f7)'

type Point = { x: number; y: number; turn: number }

/** Evenly scattered points in a circle, always the same (like sunflower seeds). */
function scatter(count: number, radius: number, firstAngle = 0): Point[] {
  return Array.from({ length: count }, (_, i) => {
    const distance = radius * Math.sqrt((i + 0.5) / count)
    const angle = firstAngle + i * 2.39996 // the golden angle, in radians
    return {
      x: 50 + distance * Math.cos(angle),
      y: 50 + distance * Math.sin(angle),
      turn: (i * 47) % 180,
    }
  })
}

const GRAINS = scatter(64, 46)
const SPECKS = scatter(9, 38, 1)
const CHUNKS = scatter(5, 28, 0.6)
const LEAVES = scatter(22, 42, 0.3)

function specks(color: string): ReactNode {
  return SPECKS.map(({ x, y, turn }) => (
    <ellipse
      key={turn}
      cx={x}
      cy={y}
      rx="2.6"
      ry="1.3"
      fill={color}
      transform={`rotate(${turn} ${x} ${y})`}
    />
  ))
}

function fill(color: string): ReactNode {
  return <rect width="100" height="100" fill={color} />
}

const RICE_COLORS = ['#fff3cf', '#f7cf72', '#ffffff', '#f0a834']

const FOOD = {
  rice: (
    <>
      {fill('#d98e22')}
      {GRAINS.map(({ x, y, turn }, i) => (
        <ellipse
          key={i}
          cx={x}
          cy={y}
          rx="6"
          ry="1.7"
          fill={RICE_COLORS[i % 4]}
          transform={`rotate(${turn} ${x} ${y})`}
        />
      ))}
      {specks('#2f7a3f')}
    </>
  ),
  dosa: (
    <>
      {fill('#c4581f')}
      {[
        [36, 40],
        [62, 37],
        [51, 63],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y + 2} r="17" fill="#8f3a10" opacity=".45" />
          <circle cx={x} cy={y} r="17" fill="#fbf6ea" />
          <circle cx={x} cy={y} r="11" fill="none" stroke="#e6ddc6" strokeWidth="1.5" />
        </g>
      ))}
      {specks('#2f7a3f')}
    </>
  ),
  noodles: (
    <>
      {fill('#6d3216')}
      <g fill="none" stroke="#f2c469" strokeWidth="4" strokeLinecap="round">
        <path d="M8 40c18-26 40 14 58-8s26 2 30 6M6 58c20-22 34 16 54-6s30-4 38 4" />
        <path d="M14 76c14-20 32 10 48-6s24-4 30 0M22 20c14 12 26-10 40 2s18 8 26 2" />
        <path d="M30 90c12-14 26 4 42-10M34 34c8 12 0 22 14 30s22-8 30 4" stroke="#ffdf9b" />
      </g>
      <g strokeWidth="4" strokeLinecap="round">
        <path d="M30 48l12-5M66 70l11 4" stroke="#e4602a" />
        <path d="M58 26l10 7M26 68l9 6" stroke="#5aa148" />
      </g>
    </>
  ),
  greens: (
    <>
      {fill('#2d6b36')}
      {LEAVES.map(({ x, y, turn }, i) => (
        <ellipse
          key={i}
          cx={x}
          cy={y}
          rx="13"
          ry="6"
          fill={['#6fb04d', '#3f8d43', '#a5cf6b'][i % 3]}
          transform={`rotate(${turn} ${x} ${y})`}
        />
      ))}
      {CHUNKS.map(({ x, y }, i) => (
        <circle key={i} cx={x} cy={y} r="6.5" fill={i % 2 ? '#e8c680' : '#d8452e'} />
      ))}
    </>
  ),
  sweets: (
    <>
      {fill('#e59a2b')}
      {[
        [35, 37],
        [65, 41],
        [47, 66],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y} r="16" fill="#77310f" />
          <circle cx={x} cy={y} r="13" fill="#944318" />
          <ellipse cx={x - 5} cy={y - 6} rx="5" ry="3" fill="#dba06f" opacity=".8" />
        </g>
      ))}
      {specks('#9fc15a')}
    </>
  ),
  seafood: (
    <>
      {fill('#d85f28')}
      <g fill="none" strokeLinecap="round">
        <path d="M24 46a15 15 0 0 1 27-11" stroke="#ffc1a0" strokeWidth="11" />
        <path d="M78 42a15 15 0 0 1-9 27" stroke="#ffc1a0" strokeWidth="11" />
        <path d="M54 82a15 15 0 0 1-26-11" stroke="#ffc1a0" strokeWidth="11" />
      </g>
      <g fill="none" stroke="#ee8459" strokeWidth="1.8" strokeLinecap="round">
        <path d="M27 36l8 5M35 29l4 8M45 27l0 8M82 52l-9 0M79 62l-8-4M30 81l6-7M41 86l1-9" />
      </g>
      {specks('#2f7a3f')}
    </>
  ),
  chaat: (
    <>
      {fill('#2f7747')}
      {[
        [33, 35],
        [66, 34],
        [50, 54],
        [27, 66],
        [72, 68],
      ].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y} r="15" fill="#c98527" />
          <circle cx={x} cy={y - 1} r="13" fill="#edb851" />
          <circle cx={x} cy={y} r="6" fill="#7b4513" />
          <circle cx={x + 1} cy={y + 1} r="4" fill="#d8452e" />
        </g>
      ))}
      {specks('#ffe08a')}
    </>
  ),
  curry: (
    <>
      {fill('#cf4f1c')}
      <path d="M12 62c14-26 34 6 46-16s24-10 32-2" fill="none" stroke="#f08a3f" strokeWidth="9" />
      {CHUNKS.map(({ x, y, turn }, i) => (
        <rect
          key={i}
          x={x - 8}
          y={y - 8}
          width="16"
          height="16"
          rx="4"
          fill="#fbe8c4"
          transform={`rotate(${turn} ${x} ${y})`}
        />
      ))}
      <path
        d="M30 78c12 8 28 8 40-4"
        fill="none"
        stroke="#ffe6c0"
        strokeWidth="3"
        strokeLinecap="round"
      />
      {specks('#2f7a3f')}
    </>
  ),
} satisfies Record<string, ReactNode>

/** First match wins, so "Veg Hakka Noodles" is noodles and "Lemon Rice" is rice. */
const WORDS: [RegExp, keyof typeof FOOD][] = [
  [/noodle|chinese|manchurian|kung pao|schezwan/i, 'noodles'],
  [/biryani|rice|khichdi/i, 'rice'],
  [/dosa|idli|vada\b(?! pav)|upma|south indian/i, 'dosa'],
  [/salad|sprout|bowl|healthy/i, 'greens'],
  [/jamun|rasmalai|custard|brownie|chikki|dessert/i, 'sweets'],
  [/prawn|fish|crab|seafood|coastal/i, 'seafood'],
  [/puri|chaat|pav|dabeli|roll|street/i, 'chaat'],
]

export default function Katori({ food, size }: { food: string; size: number | string }) {
  const kind = WORDS.find(([pattern]) => pattern.test(food))?.[1] ?? 'curry'
  return (
    <Box
      aria-hidden="true"
      sx={{
        width: size,
        aspectRatio: '1',
        flexShrink: 0,
        padding: '4%',
        borderRadius: '50%',
        background: STEEL,
        boxShadow: '0 2px 5px rgba(10, 25, 17, 0.28)',
      }}
    >
      <Box
        component="svg"
        viewBox="0 0 100 100"
        sx={{ display: 'block', width: '100%', borderRadius: '50%', border: '1px solid #7d8a83' }}
      >
        {FOOD[kind]}
      </Box>
    </Box>
  )
}
