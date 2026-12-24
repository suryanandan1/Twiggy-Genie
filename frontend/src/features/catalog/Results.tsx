import Box from '@mui/material/Box'
import LinearProgress from '@mui/material/LinearProgress'
import MenuItem from '@mui/material/MenuItem'
import Pagination from '@mui/material/Pagination'
import Skeleton from '@mui/material/Skeleton'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import type { ReactNode } from 'react'

import type { SearchFilters } from '../../api/catalog'
import ErrorState from '../../components/ErrorState'
import { useResource } from '../../hooks/useResource'
import type { Page } from '../../types/catalog'
import { plural } from '../../utils/format'
import { type Filters, PAGE_SIZE, SORTS, toApiFilters } from './filters'
import NoResults from './NoResults'

interface ResultsProps<Item> {
  filters: Filters
  onChange: (changes: Partial<Filters>) => void
  load: (filters: SearchFilters, signal: AbortSignal) => Promise<Page<Item>>
  one: string
  many: string
  /** Extra buttons next to the sorting (the Filters button on phones). */
  tools?: ReactNode
  children: (items: Item[]) => ReactNode
}

/** One page of search results: count, sorting, loading, empty, error and paging. */
export default function Results<Item>({
  filters,
  onChange,
  load,
  one,
  many,
  tools,
  children,
}: ResultsProps<Item>) {
  const request = toApiFilters(filters)
  const { data, error, loading, reload } = useResource(
    JSON.stringify(request),
    (signal) => load(request, signal),
    { keepPrevious: true },
  )
  const pages = data ? Math.ceil(data.total / PAGE_SIZE[filters.view]) : 0

  return (
    <Box component="section" aria-label="Results" aria-busy={loading} sx={{ minWidth: 0 }}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        spacing={1.5}
        sx={{ alignItems: { sm: 'center' }, justifyContent: 'space-between', mb: 2 }}
      >
        <Typography role="status" sx={{ fontWeight: 640 }}>
          {data ? plural(data.total, one, many) : 'Searching…'}
        </Typography>
        <Stack direction="row" spacing={1}>
          {tools}
          <TextField
            select
            size="small"
            label="Sort by"
            value={filters.sort}
            onChange={(event) => onChange({ sort: event.target.value })}
            sx={{ minWidth: 168, flex: 1 }}
          >
            {SORTS[filters.view].map((option) => (
              <MenuItem key={option.value} value={option.value}>
                {option.label}
              </MenuItem>
            ))}
          </TextField>
        </Stack>
      </Stack>
      <Box sx={{ height: 4, mb: 1 }}>
        {loading && data ? <LinearProgress aria-label="Updating results" /> : null}
      </Box>

      {error ? <ErrorState error={error} onRetry={reload} /> : null}
      {!data && loading ? <ResultsSkeleton /> : null}
      {data && !error ? (
        <Box sx={{ opacity: loading ? 0.55 : 1, transition: 'opacity 120ms' }}>
          {data.items.length > 0 ? (
            children(data.items)
          ) : (
            <NoResults applied={data.applied_filters} filters={filters} onChange={onChange} />
          )}
        </Box>
      ) : null}
      {data && pages > 1 ? (
        <Pagination
          count={pages}
          page={Math.min(filters.page, pages)}
          color="primary"
          onChange={(_event, page) => {
            onChange({ page })
            window.scrollTo({ top: 0 })
          }}
          sx={{ mt: 4, '& ul': { justifyContent: 'center' } }}
        />
      ) : null}
    </Box>
  )
}

function ResultsSkeleton() {
  return (
    <Stack spacing={2} aria-hidden="true">
      {[0, 1, 2, 3].map((row) => (
        <Stack key={row} direction="row" spacing={2} sx={{ alignItems: 'center' }}>
          <Skeleton variant="circular" width={68} height={68} />
          <Box sx={{ flexGrow: 1 }}>
            <Skeleton width="45%" height={30} />
            <Skeleton width="70%" />
            <Skeleton width="30%" />
          </Box>
        </Stack>
      ))}
    </Stack>
  )
}
