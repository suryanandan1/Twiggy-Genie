import Box from '@mui/material/Box'
import type { ReactNode } from 'react'

import { LogoMark } from '../../components/Logo'
import PageHeader from '../../components/PageHeader'

/** The narrow frame of the login and sign-up pages. */
export default function AuthPage({
  title,
  intro,
  children,
}: {
  title: string
  intro: ReactNode
  children: ReactNode
}) {
  return (
    <Box
      sx={{
        maxWidth: 520,
        mx: 'auto',
        p: { xs: 0, sm: 5 },
        borderRadius: 3,
        border: { sm: 1 },
        borderColor: { sm: 'divider' },
        bgcolor: { sm: 'background.paper' },
      }}
    >
      <Box sx={{ mb: 2 }}>
        <LogoMark size={48} />
      </Box>
      <PageHeader title={title}>{intro}</PageHeader>
      {children}
    </Box>
  )
}
