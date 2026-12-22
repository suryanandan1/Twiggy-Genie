import ChatIcon from '@mui/icons-material/ChatBubbleOutlined'
import HubIcon from '@mui/icons-material/Hub'
import VerifiedUserIcon from '@mui/icons-material/VerifiedUser'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'

import FeatureCard from '../components/FeatureCard'
import BackendStatusCard from '../features/system-status/BackendStatusCard'
import { formatInr } from '../utils/format'

const HIGH_VALUE_ORDER_LIMIT_INR = 2000

export default function HomePage() {
  return (
    <Stack spacing={5}>
      <Box component="section" sx={{ pt: { xs: 2, md: 6 } }}>
        <Typography variant="h3" component="h1" sx={{ fontWeight: 700, mb: 2 }}>
          Order food by just asking.
        </Typography>
        <Typography variant="h6" component="p" color="text.secondary" sx={{ maxWidth: 680 }}>
          Twiggy Genie is an AI food-ordering assistant. Describe what you feel like eating and it
          finds restaurants, builds your cart and places the order only after you confirm. It always
          respects your diet, allergies and budget.
        </Typography>
      </Box>

      <Alert severity="info" variant="outlined">
        Ordering is not open yet. This early build contains the platform foundation; sign-up,
        restaurants and the assistant arrive in the next releases.
      </Alert>

      <Box
        component="section"
        aria-label="Features"
        sx={{
          display: 'grid',
          gap: 2,
          gridTemplateColumns: { xs: '1fr', md: 'repeat(3, 1fr)' },
        }}
      >
        <FeatureCard icon={<ChatIcon />} title="Talk to order">
          Ask in plain language. The assistant searches menus, fills your cart, lets you change
          quantities or swap dishes, and shows a full preview before anything is ordered.
        </FeatureCard>
        <FeatureCard icon={<VerifiedUserIcon />} title="Safe by design">
          Allergen, diet and budget rules are enforced by the server on every cart change, not just
          by the AI. Orders above {formatInr(HIGH_VALUE_ORDER_LIMIT_INR)} need an extra
          confirmation.
        </FeatureCard>
        <FeatureCard icon={<HubIcon />} title="Works with any MCP client">
          Connect your own AI assistant to Twiggy&apos;s remote MCP server at /mcp and order with
          the same tools the built-in assistant uses.
        </FeatureCard>
      </Box>

      <BackendStatusCard />
    </Stack>
  )
}
