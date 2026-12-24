import CheckIcon from '@mui/icons-material/CheckCircleOutlined'
import RefusedIcon from '@mui/icons-material/RemoveCircleOutlined'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

import { plural } from '../../utils/format'
import type { ToolStep } from './chat'

/**
 * What the genie did, step by step: which MCP tools ran, with which inputs,
 * and what came out. Closed at first; <details> opens it without any code.
 *
 * The server already leaves secrets out of these events. The filter below is
 * a second barrier, in case a new tool ever forgets to.
 */
const NEVER_SHOW = /token|secret|password|authorization|confirmation|idempotency/i

export default function ToolTrace({ steps }: { steps: ToolStep[] }) {
  const running = steps.find((step) => step.ok === null)
  const refused = steps.filter((step) => step.ok === false).length
  return (
    <Box
      component="details"
      sx={{
        typography: 'body2',
        borderRadius: 2.5,
        border: 1,
        borderColor: 'divider',
        bgcolor: 'background.paper',
        '& > summary': { cursor: 'pointer', px: 1.5, py: 1, borderRadius: 2.5 },
      }}
    >
      <summary>
        {running ? `${running.label}…` : `Used ${plural(steps.length, 'tool')}`}
        {refused > 0 ? `, ${refused} refused` : ''}
      </summary>
      <Box component="ol" sx={{ listStyle: 'none', m: 0, p: 1.5, pt: 0.5 }}>
        {steps.map((step) => (
          <Box
            component="li"
            key={step.id}
            sx={{ display: 'grid', gridTemplateColumns: '20px minmax(0, 1fr)', gap: 1, py: 0.75 }}
          >
            <Box sx={{ pt: 0.25 }}>
              <StepIcon ok={step.ok} />
            </Box>
            <div>
              <Box component="span" sx={{ fontWeight: 640 }}>
                {step.label}
              </Box>{' '}
              <Box component="code" sx={{ color: 'text.secondary', fontSize: '0.8125rem' }}>
                {step.tool}
              </Box>
              <Inputs values={step.arguments} />
              {step.summary ? (
                <Typography variant="body2" color="textSecondary">
                  {step.summary}
                </Typography>
              ) : null}
            </div>
          </Box>
        ))}
      </Box>
    </Box>
  )
}

function StepIcon({ ok }: { ok: boolean | null }) {
  if (ok === null) return <CircularProgress size={16} aria-label="Running" />
  return ok ? (
    <CheckIcon color="success" titleAccess="Done" sx={{ fontSize: 18 }} />
  ) : (
    <RefusedIcon color="error" titleAccess="Refused" sx={{ fontSize: 18 }} />
  )
}

function Inputs({ values }: { values: Record<string, unknown> }) {
  const shown = Object.entries(values).filter(
    ([name, value]) => value !== null && !NEVER_SHOW.test(name),
  )
  if (shown.length === 0) return null
  return (
    <Typography variant="body2" component="div" sx={{ overflowWrap: 'anywhere' }}>
      {shown.map(([name, value]): ReactNode => (
        <Box component="span" key={name} sx={{ mr: 1.5 }}>
          {name.replaceAll('_', ' ')}:{' '}
          {typeof value === 'object' ? JSON.stringify(value) : `${value}`}
        </Box>
      ))}
    </Typography>
  )
}
