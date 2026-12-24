import AddIcon from '@mui/icons-material/Add'
import HistoryIcon from '@mui/icons-material/History'
import CartIcon from '@mui/icons-material/ShoppingBagOutlined'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Drawer from '@mui/material/Drawer'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { type ReactNode, useState } from 'react'
import { Link as RouterLink, useNavigate, useParams, useSearchParams } from 'react-router'

import EmptyState from '../components/EmptyState'
import ErrorState from '../components/ErrorState'
import { useCart } from '../context/cart'
import { useGenie } from '../context/genie'
import CartPanel from '../features/cart/CartPanel'
import ChatLog from '../features/genie/ChatLog'
import Composer from '../features/genie/Composer'
import ConversationList from '../features/genie/ConversationList'
import Welcome from '../features/genie/Welcome'
import { useResource } from '../hooks/useResource'
import { useSubmit } from '../hooks/useSubmit'
import { errorCode } from '../utils/errors'
import { formatInr } from '../utils/format'

/** Earlier chats, the conversation, and the live cart. The side parts become drawers. */
export default function GeniePage() {
  const { conversationId } = useParams()
  const { cart } = useCart()
  const [drawer, setDrawer] = useState<'chats' | 'cart' | null>(null)
  const closeDrawer = () => setDrawer(null)

  const cartPanel = (
    <CartPanel
      empty={
        <Typography color="textSecondary">
          Whatever you or the genie add shows up here at once.
        </Typography>
      }
    />
  )
  return (
    <Box
      sx={{
        flexGrow: 1,
        minHeight: 0,
        display: 'grid',
        gridTemplateColumns: {
          xs: 'minmax(0, 1fr)',
          md: 'minmax(0, 1fr) 340px',
          lg: '272px minmax(0, 1fr) 360px',
        },
      }}
    >
      <title>Genie · Twiggy Genie</title>
      <Box
        component="aside"
        aria-label="Chats"
        sx={{
          display: { xs: 'none', lg: 'block' },
          overflowY: 'auto',
          borderRight: 1,
          borderColor: 'divider',
          p: 2,
        }}
      >
        <NewChatButton fullWidth />
        <Box sx={{ mt: 2 }}>
          <ConversationList currentId={conversationId} />
        </Box>
      </Box>

      <Box sx={{ minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        <Stack
          direction="row"
          spacing={1}
          sx={{
            display: { lg: 'none' },
            px: 2,
            py: 1,
            borderBottom: 1,
            borderColor: 'divider',
          }}
        >
          <Button startIcon={<HistoryIcon />} onClick={() => setDrawer('chats')}>
            Chats
          </Button>
          <NewChatButton />
          <Button
            startIcon={<CartIcon />}
            onClick={() => setDrawer('cart')}
            sx={{ display: { md: 'none' }, ml: 'auto !important' }}
          >
            {cart && cart.items.length > 0 ? formatInr(cart.pricing.total) : 'Cart'}
          </Button>
        </Stack>
        {/* A new key per chat, so nothing typed in one appears in another. */}
        {conversationId ? <OpenChat key={conversationId} id={conversationId} /> : <NewChat />}
      </Box>

      <Box
        component="aside"
        aria-label="Cart"
        sx={{
          display: { xs: 'none', md: 'block' },
          overflowY: 'auto',
          borderLeft: 1,
          borderColor: 'divider',
          p: 2,
        }}
      >
        {cartPanel}
      </Box>

      <Drawer open={drawer === 'chats'} onClose={closeDrawer}>
        <Box role="region" aria-label="Chats" sx={{ width: 300, p: 2 }}>
          <Typography variant="h3" component="h2" sx={{ mb: 1.5 }}>
            Your chats
          </Typography>
          <ConversationList currentId={conversationId} onOpen={closeDrawer} />
        </Box>
      </Drawer>
      <Drawer
        anchor="bottom"
        open={drawer === 'cart'}
        onClose={closeDrawer}
        slotProps={{ paper: { sx: { borderRadius: '16px 16px 0 0', maxHeight: '88dvh' } } }}
      >
        <Box sx={{ p: 2 }}>
          {cartPanel}
          <Button fullWidth onClick={closeDrawer} sx={{ mt: 1 }}>
            Back to the chat
          </Button>
        </Box>
      </Drawer>
    </Box>
  )
}

function NewChatButton({ fullWidth = false }: { fullWidth?: boolean }) {
  return (
    <Button
      fullWidth={fullWidth}
      variant={fullWidth ? 'outlined' : 'text'}
      startIcon={<AddIcon />}
      component={RouterLink}
      to="/genie"
    >
      New chat
    </Button>
  )
}

function NewChat() {
  const { start } = useGenie()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [unsent, setUnsent] = useState(params.get('ask') ?? '')
  const { busy, error, submit } = useSubmit(async (message: string) => {
    setUnsent(message) // comes back into the box if the chat cannot be started
    const id = await start(message)
    await navigate(`/genie/${id}`)
  })
  return (
    <>
      <Scroller>
        <Welcome busy={busy} onPick={(message) => void submit(message)} />
      </Scroller>
      <Footer>
        {error ? <ErrorState error={error} onRetry={() => void submit(unsent)} /> : null}
        <Composer
          key={error ? 'failed' : 'new'}
          autoFocus
          label="Tell the genie what you want"
          initialText={unsent}
          waiting={busy}
          onSend={(message) => void submit(message)}
        />
      </Footer>
    </>
  )
}

const ONLY_FOR_SCREEN_READERS = {
  position: 'absolute',
  width: '1px',
  height: '1px',
  m: 0,
  overflow: 'hidden',
  clipPath: 'inset(50%)',
}

function OpenChat({ id }: { id: string }) {
  const { chats, load, send, retry, answer } = useGenie()
  const { error, reload } = useResource(`chat:${id}`, () => load(id))
  const chat = chats[id]

  if (!chat) {
    const gone = ['conversation_not_found', 'validation_error'].includes(errorCode(error) ?? '')
    return (
      <Box sx={{ p: 3 }}>
        {gone ? (
          <EmptyState isPage title="This chat does not exist" action={<NewChatButton />}>
            It may have been deleted.
          </EmptyState>
        ) : error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : (
          <Stack spacing={2} aria-busy="true" aria-label="Loading the chat">
            <Skeleton variant="rounded" width="50%" height={44} sx={{ alignSelf: 'flex-end' }} />
            <Skeleton variant="rounded" width="75%" height={96} />
          </Stack>
        )}
      </Box>
    )
  }
  const onSend = (message: string) => void send(id, message)
  return (
    <>
      <Box component="h1" sx={ONLY_FOR_SCREEN_READERS}>
        Chat with the genie
      </Box>
      <Scroller>
        <ChatLog
          chat={chat}
          onSend={onSend}
          onRetry={() => void retry(id)}
          onAnswer={(decision) => void answer(id, decision)}
        />
      </Scroller>
      <Footer>
        <Composer
          autoFocus
          label="Change something, or ask for more"
          waiting={chat.phase !== 'idle'}
          onSend={onSend}
        />
      </Footer>
    </>
  )
}

/**
 * Scrolls, and stays at the newest message by itself: in a reversed column the
 * browser keeps the end in view while the text grows.
 */
function Scroller({ children }: { children: ReactNode }) {
  return (
    <Box
      sx={{
        flexGrow: 1,
        minHeight: 0,
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column-reverse',
      }}
    >
      <Box sx={{ width: '100%', maxWidth: 820, mx: 'auto', mb: 'auto', p: { xs: 2, sm: 3 } }}>
        {children}
      </Box>
    </Box>
  )
}

function Footer({ children }: { children: ReactNode }) {
  return (
    <Stack
      spacing={1.5}
      sx={{ width: '100%', maxWidth: 820, mx: 'auto', px: { xs: 2, sm: 3 }, pb: 2 }}
    >
      {children}
    </Stack>
  )
}
