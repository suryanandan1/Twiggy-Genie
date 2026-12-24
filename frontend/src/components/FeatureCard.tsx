import Card from '@mui/material/Card'
import CardContent from '@mui/material/CardContent'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

interface FeatureCardProps {
  icon: ReactNode
  title: string
  children: ReactNode
}

export default function FeatureCard({ icon, title, children }: FeatureCardProps) {
  return (
    <Card variant="outlined" sx={{ height: '100%' }}>
      <CardContent>
        <Stack spacing={1.5}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', color: 'primary.main' }}>
            {icon}
            <Typography variant="h4" component="h2" color="textPrimary">
              {title}
            </Typography>
          </Stack>
          <Typography variant="body2" color="textSecondary">
            {children}
          </Typography>
        </Stack>
      </CardContent>
    </Card>
  )
}
