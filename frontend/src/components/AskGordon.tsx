// "Ask Gordon" button that opens Gordon in a sheet, with the open recipe (and step) as context (ADR-049).
import { useState } from 'react'
import { GordonPanel } from '../gordon'
import { Icon } from './Icon'
import { Sheet } from './ui'

export function AskGordon({ recipeId, step, className = 'btn btn-secondary' }: { recipeId: string; step?: number; className?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className={className} onClick={() => setOpen(true)}><Icon name="chef" size={20} /> Ask Gordon</button>
      {open && <Sheet title="Ask Gordon" onClose={() => setOpen(false)}><GordonPanel recipeId={recipeId} step={step} /></Sheet>}
    </>
  )
}
