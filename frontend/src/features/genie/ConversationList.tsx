import DeleteIcon from '@mui/icons-material/DeleteOutlined'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import List from '@mui/material/List'
import ListItem from '@mui/material/ListItem'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemText from '@mui/material/ListItemText'
import Skeleton from '@mui/material/Skeleton'
import Typography from '@mui/material/Typography'
import { useState } from 'react'
import { Link as RouterLink, useNavigate } from 'react-router'

import { fetchConversations } from '../../api/agent'
import ConfirmDialog from '../../components/ConfirmDialog'
import ErrorState from '../../components/ErrorState'
import { useGenie } from '../../context/genie'
import { useNotify } from '../../context/notifications'
import { useResource } from '../../hooks/useResource'
import type { Conversation } from '../../types/agent'
import { errorMessage } from '../../utils/errors'
import { formatIstDateTime } from '../../utils/format'

/** Earlier chats, newest first. */
export default function ConversationList({
  currentId,
  onOpen,
}: {
  currentId?: string
  onOpen?: () => void
}) {
  const { revision, remove } = useGenie()
  const notify = useNotify()
  const navigate = useNavigate()
  const [deleting, setDeleting] = useState<Conversation | null>(null)
  const { data, error, reload } = useResource(`conversations:${revision}`, fetchConversations, {
    keepPrevious: true,
  })

  async function onDelete({ id }: Conversation) {
    setDeleting(null)
    try {
      if (id === currentId) await navigate('/genie')
      await remove(id)
    } catch (cause) {
      notify(errorMessage(cause), { severity: 'error' })
    }
  }

  if (!data) {
    if (error) return <ErrorState error={error} onRetry={reload} />
    return (
      <Box aria-hidden="true">
        {[0, 1, 2].map((row) => (
          <Skeleton key={row} height={56} />
        ))}
      </Box>
    )
  }
  if (data.conversations.length === 0) {
    return (
      <Typography variant="body2" color="textSecondary" sx={{ px: 1 }}>
        Your chats are kept here.
      </Typography>
    )
  }
  return (
    <>
      <List disablePadding aria-label="Your chats">
        {data.conversations.map((conversation) => {
          const title = conversation.title ?? 'New chat'
          return (
            <ListItem
              key={conversation.id}
              disablePadding
              secondaryAction={
                <IconButton
                  edge="end"
                  size="small"
                  aria-label={`Delete chat: ${title}`}
                  onClick={() => setDeleting(conversation)}
                >
                  <DeleteIcon fontSize="small" />
                </IconButton>
              }
            >
              <ListItemButton
                component={RouterLink}
                to={`/genie/${conversation.id}`}
                selected={conversation.id === currentId}
                aria-current={conversation.id === currentId ? 'page' : undefined}
                onClick={onOpen}
                sx={{ borderRadius: 2.5 }}
              >
                <ListItemText
                  primary={title}
                  secondary={formatIstDateTime(conversation.updated_at)}
                  slotProps={{ primary: { noWrap: true }, secondary: { variant: 'caption' } }}
                />
              </ListItemButton>
            </ListItem>
          )
        })}
      </List>
      {deleting ? (
        <ConfirmDialog
          title="Delete this chat?"
          confirmLabel="Delete chat"
          cancelLabel="Keep it"
          danger
          onCancel={() => setDeleting(null)}
          onConfirm={() => void onDelete(deleting)}
        >
          <Typography>
            “{deleting.title ?? 'New chat'}” is deleted for good. Your cart and orders stay.
          </Typography>
        </ConfirmDialog>
      ) : null}
    </>
  )
}
