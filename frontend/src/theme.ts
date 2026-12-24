import '@fontsource-variable/anek-latin/standard.css'

import { createTheme } from '@mui/material/styles'

// The look of the app in one place. Idea: a steel thali on a banana leaf.
// Curry-leaf green leads, turmeric marks the genie and the one main action,
// and the neutrals are cool like steel. Every text colour keeps a contrast of
// at least 4.5:1 on its background in both themes (checked by the e2e tests).

declare module '@mui/material/styles' {
  interface Palette {
    /** The veg / egg / non-veg marks printed on Indian food. */
    mark: { veg: string; egg: string; nonveg: string }
    /** Quiet areas inside a page or card. */
    sunken: string
    /** Behind things the genie says or suggests. */
    genie: { background: string; border: string }
  }
  interface PaletteOptions {
    mark?: Palette['mark']
    sunken?: string
    genie?: Palette['genie']
  }
}

const FONT = '"Anek Latin Variable", "Nirmala UI", "Noto Sans Devanagari", system-ui, sans-serif'

export const theme = createTheme({
  // Colours become CSS variables, so switching the theme needs no re-render.
  cssVariables: { colorSchemeSelector: 'data-theme' },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: '#1b6b46', dark: '#124c31', light: '#dcede3', contrastText: '#ffffff' },
        secondary: { main: '#f0ae1b', dark: '#d2940a', light: '#fdeec6', contrastText: '#241a00' },
        error: { main: '#b0301d' },
        warning: { main: '#8f5400' },
        info: { main: '#2a5f8f' },
        success: { main: '#256e35' },
        background: { default: '#eff3ee', paper: '#ffffff' },
        text: { primary: '#14211a', secondary: '#4c5b52' },
        divider: 'rgba(20, 33, 26, 0.14)',
        mark: { veg: '#0b7a33', egg: '#9a6500', nonveg: '#a5301c' },
        sunken: '#e6ece6',
        genie: { background: '#fff7e0', border: '#ecd08a' },
      },
    },
    dark: {
      palette: {
        primary: { main: '#83d3a7', dark: '#5fb98a', light: '#1d3a2b', contrastText: '#06281a' },
        secondary: { main: '#f4bf47', dark: '#dba42a', light: '#3a2f12', contrastText: '#241a00' },
        error: { main: '#ff9d8c' },
        warning: { main: '#f2b661' },
        info: { main: '#93c3ee' },
        success: { main: '#8bd79a' },
        background: { default: '#0d1411', paper: '#161f1a' },
        text: { primary: '#e6ede8', secondary: '#a3b3a9' },
        divider: 'rgba(230, 237, 232, 0.16)',
        mark: { veg: '#55c97d', egg: '#e8b33a', nonveg: '#f08a75' },
        sunken: '#1e2923',
        genie: { background: '#251f10', border: '#57471c' },
      },
    },
  },
  shape: { borderRadius: 5 }, // sx={{ borderRadius: 3 }} is 15px
  typography: {
    fontFamily: FONT,
    fontSize: 15,
    h1: {
      fontSize: 'clamp(2.5rem, 1.6rem + 4vw, 4.25rem)',
      fontWeight: 760,
      fontStretch: '118%',
      lineHeight: 1,
      letterSpacing: '-0.02em',
    },
    h2: { fontSize: '1.875rem', fontWeight: 720, fontStretch: '112%', lineHeight: 1.15 },
    h3: { fontSize: '1.375rem', fontWeight: 700, fontStretch: '108%', lineHeight: 1.25 },
    h4: { fontSize: '1.125rem', fontWeight: 680, lineHeight: 1.3 },
    subtitle1: { fontSize: '1.125rem', lineHeight: 1.5 },
    body1: { fontSize: '1rem', lineHeight: 1.5 },
    body2: { fontSize: '0.9375rem', lineHeight: 1.45 },
    caption: { fontSize: '0.8125rem', lineHeight: 1.4 },
    button: { fontSize: '1rem', textTransform: 'none', fontWeight: 640, lineHeight: 1.5 },
  },
  components: {
    MuiTypography: {
      // Material UI makes these an <h6>, which screen readers announce as a heading.
      defaultProps: { variantMapping: { subtitle1: 'p', subtitle2: 'p' } },
    },
    MuiCssBaseline: {
      styleOverrides: {
        body: { overflowWrap: 'break-word' },
        // Digits of equal width: prices line up and do not jump while they change.
        '.numbers': { fontVariantNumeric: 'tabular-nums' },
        '@media (prefers-reduced-motion: reduce)': {
          '*, *::before, *::after': {
            animationDuration: '0.01ms !important',
            transitionDuration: '0.01ms !important',
            scrollBehavior: 'auto !important',
          },
        },
      },
    },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: { root: { borderRadius: 10, minHeight: 40 }, sizeSmall: { minHeight: 34 } },
    },
    MuiOutlinedInput: { styleOverrides: { root: { borderRadius: 11 } } },
    MuiAlert: { styleOverrides: { root: { borderRadius: 11 } } },
    MuiToggleButtonGroup: { styleOverrides: { root: { borderRadius: 11 } } },
    MuiToggleButton: {
      styleOverrides: {
        root: ({ theme }) => ({ borderRadius: 11, color: theme.vars.palette.text.secondary }),
      },
    },
    MuiDialog: { styleOverrides: { paper: { borderRadius: 18 } } },
    MuiMenu: { styleOverrides: { paper: { borderRadius: 11 } } },
    MuiCard: {
      defaultProps: { variant: 'outlined' },
      styleOverrides: { root: { borderRadius: 15 } },
    },
    MuiChip: { styleOverrides: { root: { fontWeight: 560 } } },
    MuiTextField: { defaultProps: { fullWidth: true } },
    MuiInputBase: {
      styleOverrides: {
        // The usual placeholder is too pale to read easily.
        input: ({ theme }) => ({
          '&::placeholder': { color: theme.vars.palette.text.secondary, opacity: 1 },
        }),
      },
    },
    MuiTooltip: { defaultProps: { arrow: true } },
    // Inside a sentence, colour alone does not tell everybody that this is a link.
    MuiLink: { defaultProps: { underline: 'always' } },
  },
})
