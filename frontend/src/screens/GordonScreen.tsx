// Standalone "Ask Gordon" screen (ADR-049).
import { ScreenHeader } from '../components/ui'
import { GordonPanel } from '../gordon'

export function GordonScreen() {
  return (
    <div className="screen-body gordon-screen">
      <ScreenHeader title="Ask Gordon" subtitle="Cooking questions, substitutions, measurements and timers." />
      <GordonPanel />
    </div>
  )
}
