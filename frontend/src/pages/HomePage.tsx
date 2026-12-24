import GenieIcon from '@mui/icons-material/AutoAwesomeOutlined'
import HubIcon from '@mui/icons-material/HubOutlined'
import ShieldIcon from '@mui/icons-material/VerifiedUserOutlined'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Link from '@mui/material/Link'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { Link as RouterLink, useNavigate } from 'react-router'

import FeatureCard from '../components/FeatureCard'
import { useAuth } from '../context/auth'
import { useGenie } from '../context/genie'
import Composer from '../features/genie/Composer'
import ActiveOrder from '../features/home/ActiveOrder'
import CuisineThali from '../features/home/CuisineThali'
import BackendStatusCard from '../features/system-status/BackendStatusCard'
import { useSubmit } from '../hooks/useSubmit'
import { errorMessage } from '../utils/errors'
import { formatInr } from '../utils/format'

const HIGH_VALUE_ORDER_LIMIT_INR = 2000

export default function HomePage() {
  const { user } = useAuth()
  const { start } = useGenie()
  const navigate = useNavigate()
  const { busy, error, submit } = useSubmit(async (message: string) => {
    if (user) {
      const id = await start(message)
      await navigate(`/genie/${id}`)
    } else {
      // After the login, the words wait in the chat's input box.
      const from = { pathname: '/genie', search: `?ask=${encodeURIComponent(message)}`, hash: '' }
      await navigate('/login', { state: { from } })
    }
  })

  return (
    <Stack spacing={{ xs: 5, md: 8 }}>
      <title>Twiggy Genie: order food by just asking</title>
      {user ? <ActiveOrder /> : null}
      <Box
        component="section"
        aria-label="Ask the genie"
        sx={{
          display: 'grid',
          gap: { xs: 5, md: 8 },
          alignItems: 'center',
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 1.15fr) minmax(0, 1fr)' },
        }}
      >
        <div>
          <Typography variant="h1">Order food by just asking.</Typography>
          <Typography variant="subtitle1" sx={{ mt: 2.5, mb: 3.5, maxWidth: '54ch' }}>
            Say what you feel like eating, in English, Hindi or Hinglish. The genie searches real
            menus, fills your cart and places the order only after you confirm. It always respects
            your diet, allergies and budget.
          </Typography>
          <Composer
            label="Something spicy under ₹300"
            waiting={busy}
            onSend={(message) => void submit(message)}
          />
          {error ? (
            <Alert severity="error" sx={{ mt: 1.5 }}>
              {errorMessage(error)}
            </Alert>
          ) : null}
          <Typography sx={{ mt: 2 }}>
            Or{' '}
            <Link component={RouterLink} to="/restaurants">
              browse the restaurants
            </Link>{' '}
            yourself.
          </Typography>
        </div>
        <CuisineThali />
      </Box>

      <Box
        component="section"
        aria-label="Features"
        sx={{
          display: 'grid',
          gap: 2,
          gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'repeat(3, minmax(0, 1fr))' },
        }}
      >
        <FeatureCard icon={<GenieIcon />} title="Talk to order">
          The assistant searches menus, fills your cart, lets you change quantities or swap dishes,
          and shows a full preview before anything is ordered. You can open every step it took.
        </FeatureCard>
        <FeatureCard icon={<ShieldIcon />} title="Safe by design">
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
