import type { GenieState, GenieStore } from '../features/genie/store'
import { createRequiredContext } from './createRequiredContext'

export type Genie = GenieState &
  Pick<GenieStore, 'load' | 'start' | 'send' | 'retry' | 'answer' | 'remove'>

export const [GenieContext, useGenie] = createRequiredContext<Genie>('useGenie')
