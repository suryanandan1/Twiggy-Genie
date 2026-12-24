import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

interface EmptyStateProps {
  title: string
  children: ReactNode
  /** What the user can do next. */
  action?: ReactNode
  /** Nothing else is on the page, so the title is its main heading. */
  isPage?: boolean
}

/** Shown where a list would be: says why it is empty and what to do about it. */
export default function EmptyState({ title, children, action, isPage = false }: EmptyStateProps) {
  return (
    <Stack
      spacing={1.5}
      sx={{
        alignItems: 'flex-start',
        p: { xs: 3, sm: 5 },
        borderRadius: 3,
        bgcolor: 'sunken',
      }}
    >
      <Typography variant="h3" component={isPage ? 'h1' : 'h2'}>
        {title}
      </Typography>
      <Typography component="div" color="textSecondary" sx={{ maxWidth: '60ch' }}>
        {children}
      </Typography>
      {action}
    </Stack>
  )
}
