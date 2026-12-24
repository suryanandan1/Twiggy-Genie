import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import Stack from '@mui/material/Stack'
import type { ReactNode } from 'react'
import { Link as RouterLink } from 'react-router'

import { useCart } from '../../context/cart'
import type { Cart, CartIssue } from '../../types/cart'
import { budgetReason } from '../../utils/budget'

/** Problems of the whole cart, each with the step that solves it. */
export default function CartIssues({ cart }: { cart: Cart }) {
  const { askForBudget } = useCart()
  const issues = cart.issues.filter((issue) => issue.item_id === null)
  if (issues.length === 0) return null

  function solution(issue: CartIssue): ReactNode {
    if (issue.code === 'budget_exceeded') {
      return (
        <Button color="inherit" size="small" onClick={() => askForBudget(issue.message)}>
          Allow more for this order
        </Button>
      )
    }
    if (issue.code === 'delivery_address_required' || issue.code === 'outside_delivery_city') {
      return (
        <Button color="inherit" size="small" component={RouterLink} to="/profile/address">
          Delivery address
        </Button>
      )
    }
    return null
  }

  return (
    <Stack spacing={1}>
      {issues.map((issue) => (
        <Alert
          key={issue.code}
          severity="warning"
          sx={{ '& .MuiButton-root': { mt: 1, ml: -0.5 } }}
        >
          {issue.code === 'budget_exceeded' ? budgetReason(issue.message) : issue.message}
          <div>{solution(issue)}</div>
        </Alert>
      ))}
    </Stack>
  )
}
