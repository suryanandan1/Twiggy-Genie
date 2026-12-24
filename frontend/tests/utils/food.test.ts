import { describe, expect, it } from 'vitest'

import { ApiError } from '../../src/api/client'
import { limitWords, suggestionsFor } from '../../src/features/genie/suggestions'
import { budgetReason, suggestedBudget } from '../../src/utils/budget'
import { errorMessage, fieldErrors } from '../../src/utils/errors'
import { dietsAllowedBy, reasonText } from '../../src/utils/food'
import { makeDishResult, makeProfile } from '../fixtures'

const refused = (details: unknown[]) =>
  new ApiError('Check your input.', { status: 422, code: 'validation_error', details })

describe('food rules in words', () => {
  it('only offers diets that are at least as strict as the profile', () => {
    const names = (diet: Parameters<typeof dietsAllowedBy>[0]) =>
      dietsAllowedBy(diet).map((option) => option.value)
    expect(names('jain')).toEqual(['jain'])
    expect(names('veg')).toEqual(['jain', 'veg'])
    expect(names('nonveg')).toEqual(['jain', 'veg', 'eggetarian', 'nonveg'])
    expect(names(null)).toHaveLength(4)
  })

  it('says why a dish is hidden, also for a reason it does not know yet', () => {
    expect(reasonText('allergen:tree_nut')).toBe('Contains tree nut')
    expect(reasonText('allergen_unverifiable:sesame')).toBe('Cannot be checked for sesame')
    expect(reasonText('diet')).toBe('Does not fit your diet')
    expect(reasonText('brand_new_reason')).toBe('Does not match your filters')
  })
})

describe('the budget message', () => {
  const message =
    'The total would be ₹1,312.50, above your budget of ₹800.00. To spend more, call this.'

  it('is shown without its hint for programs, and gives a round amount to approve', () => {
    expect(budgetReason(message)).toBe(
      'The total would be ₹1,312.50, above your budget of ₹800.00.',
    )
    expect(suggestedBudget(message)).toBe(1350)
    expect(suggestedBudget('Too much.')).toBeNull()
  })
})

describe('errors', () => {
  it('places the words of the server next to the right field', () => {
    const error = refused([
      { field: 'body.address.pincode', message: 'Value error, must have 6 digits' },
      { field: 'body.name', message: 'Field required' },
      { field: 'body.name', message: 'a second problem' },
      { field: 'body', message: 'about the whole form' },
      'not a field error',
    ])
    expect(fieldErrors(error)).toEqual({
      'address.pincode': 'This must have 6 digits',
      name: 'Please fill this in',
    })
    expect(fieldErrors(new Error('other'))).toEqual({})
  })

  it('never shows the text of an unexpected error', () => {
    expect(errorMessage(new TypeError("reading 'x' of undefined"))).toBe(
      'Something went wrong. Please try again.',
    )
  })
})

describe('suggestions', () => {
  it('come from different dishes and restaurants', () => {
    const other = makeDishResult({ id: 'D2', name: 'Idli', base_name: 'Idli', restaurant_id: 'R2' })
    const large = makeDishResult({ id: 'D3', name: 'Masala Dosa (Large)' })
    expect(suggestionsFor(makeProfile(), [makeDishResult(), large, other]).slice(0, 2)).toEqual([
      'Order one Masala Dosa from Test Kitchen',
      'Order one Idli from Test Kitchen',
    ])
  })

  it('stay within a small budget, and work without any dish or profile', () => {
    const poor = suggestionsFor(makeProfile({ default_budget: 150, diet: 'jain' }), [])
    expect(poor[0]).toBe('Something spicy under ₹150')
    expect(poor[1]).toContain('jain meal')
    expect(suggestionsFor(null, [])).toHaveLength(2)
  })

  it('names every limit of a conversation', () => {
    expect(
      limitWords({ max_total: 300, max_eta_minutes: 30, diet: 'veg', allergens: ['tree_nut'] }),
    ).toEqual(['up to ₹300 in total', 'within 30 min', 'vegetarian', 'no tree nut'])
    expect(limitWords({})).toEqual([])
  })
})
