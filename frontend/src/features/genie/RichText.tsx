import Typography from '@mui/material/Typography'

/**
 * The genie's words. The model sometimes writes **bold**; everything else is
 * shown exactly as text. React escapes it, so a reply can never add a link, an
 * image or a script to the page, whatever a restaurant wrote in its menu.
 */
export default function RichText({ text }: { text: string }) {
  return (
    <Typography component="div" sx={{ whiteSpace: 'pre-wrap' }}>
      {text
        .split(/\*\*(.+?)\*\*/)
        .map((piece, index) => (index % 2 === 1 ? <strong key={index}>{piece}</strong> : piece))}
    </Typography>
  )
}
