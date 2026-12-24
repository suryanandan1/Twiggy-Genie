import { describe, expect, it } from 'vitest'

import {
  CLEARED,
  countActive,
  readFilters,
  toApiFilters,
  writeFilters,
} from '../../src/features/catalog/filters'

const read = (address: string) => readFilters(new URLSearchParams(address))

describe('search filters in the address', () => {
  it('are written as they were read', () => {
    const address =
      'view=dishes&q=dosa&cuisine=South+Indian&diet=jain&exclude_allergens=dairy%2Csoy' +
      '&min_spice=1&max_spice=3&max_price=250&min_rating=4&max_eta_minutes=45' +
      '&include_closed=true&sort=price_desc&page=3'
    expect(writeFilters(read(address)).toString()).toBe(address)
  })

  it('leave out everything at its default', () => {
    expect(writeFilters(read('')).toString()).toBe('')
    expect(countActive(read(''))).toBe(0)
  })

  it('ignore nonsense that somebody typed into the address bar', () => {
    const odd = read('page=-4&max_price=abc&min_spice=99&sort=hacked&view=x&min_rating=9')
    expect(odd).toEqual(read(''))
    expect(read('min_spice=4&max_spice=2')).toMatchObject({ minSpice: 4, maxSpice: 4 })
  })

  it('ask for the rating of the thing that is listed', () => {
    expect(toApiFilters(read('min_rating=4'))).toMatchObject({ min_restaurant_rating: 4 })
    expect(toApiFilters(read('view=dishes&min_rating=4&page=2'))).toMatchObject({
      min_dish_rating: 4,
      limit: 20,
      offset: 20,
    })
  })

  it('can be cleared without losing the search words', () => {
    const cleared = { ...read('q=dosa&diet=veg&max_price=200&include_closed=true'), ...CLEARED }
    expect(writeFilters(cleared).toString()).toBe('q=dosa')
  })
})
