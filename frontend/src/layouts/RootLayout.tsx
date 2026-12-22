import RestaurantMenuIcon from '@mui/icons-material/RestaurantMenu'
import AppBar from '@mui/material/AppBar'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Container from '@mui/material/Container'
import Toolbar from '@mui/material/Toolbar'
import Typography from '@mui/material/Typography'
import { Link as RouterLink, NavLink, Outlet } from 'react-router'

/** The frame around every page: top bar, page content, footer. */
export default function RootLayout() {
  return (
    <Box sx={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <AppBar position="static" color="primary" elevation={0}>
        <Toolbar>
          <Box
            component={RouterLink}
            to="/"
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 1,
              color: 'inherit',
              textDecoration: 'none',
              flexGrow: 1,
            }}
          >
            <RestaurantMenuIcon />
            <Typography variant="h6" component="span" sx={{ fontWeight: 700 }}>
              Twiggy Genie
            </Typography>
          </Box>
          <Button color="inherit" component={NavLink} to="/" end>
            Home
          </Button>
        </Toolbar>
      </AppBar>

      <Container component="main" maxWidth="lg" sx={{ flexGrow: 1, py: 4 }}>
        <Outlet />
      </Container>

      <Box component="footer" sx={{ py: 3, textAlign: 'center' }}>
        <Typography variant="caption" color="text.secondary">
          Twiggy Genie is a simulated platform. No real payments are taken and no real food is
          ordered.
        </Typography>
      </Box>
    </Box>
  )
}
