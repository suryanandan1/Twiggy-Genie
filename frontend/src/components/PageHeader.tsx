import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

interface PageHeaderProps {
  title: string
  children?: ReactNode
  /** Buttons on the right (below the title on phones). */
  actions?: ReactNode
}

export default function PageHeader({ title, children, actions }: PageHeaderProps) {
  return (
    <Box
      sx={{
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'flex-end',
        justifyContent: 'space-between',
        gap: 2,
        mb: 3,
      }}
    >
      {/* React puts <title> into the document head: the browser tab's name. */}
      <title>{`${title} · Twiggy Genie`}</title>
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="h2" component="h1">
          {title}
        </Typography>
        {children ? (
          <Typography component="div" color="textSecondary" sx={{ mt: 0.75, maxWidth: '65ch' }}>
            {children}
          </Typography>
        ) : null}
      </Box>
      {actions}
    </Box>
  )
}
