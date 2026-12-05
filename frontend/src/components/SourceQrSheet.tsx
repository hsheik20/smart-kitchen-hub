// "Open the original on your phone" sheet for the kiosk (M4.3b, ADR-045). The kiosk never leaves
// the app: the QR code holds the exact original recipe address, with the attribution beside it,
// and closing the sheet (button, ×, Escape or tapping outside) returns to the recipe.
import { useMemo } from 'react'
import { qrMatrix, qrPath, qrPayload } from '../qr'
import type { RecipeSource } from '../types'
import { Icon } from './Icon'
import { Sheet } from './ui'

export function SourceQrSheet({ url, source, onClose }: { url: string; source: RecipeSource; onClose: () => void }) {
  const payload = qrPayload(url)
  const matrix = useMemo(() => (payload ? qrMatrix(payload) : null), [payload])
  const quiet = 4                                    // standard quiet zone, in modules
  const size = matrix ? matrix.length + quiet * 2 : 0
  return (
    <Sheet title="Open the original recipe on your phone" onClose={onClose} footer={<>
      <span className="spacer" />
      <button type="button" className="btn btn-primary" onClick={onClose}><Icon name="left" size={20} /> Back to the recipe</button>
    </>}>
      <div className="qr-sheet">
        {matrix && payload ? (
          <svg className="qr-code" viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`QR code for ${payload}`}
            data-payload={payload} shapeRendering="crispEdges">
            <rect width={size} height={size} fill="#fff" />
            <path d={qrPath(matrix)} transform={`translate(${quiet} ${quiet})`} fill="#000" />
          </svg>
        ) : <p className="hint">This link can't be shown as a QR code.</p>}
        <div className="qr-details">
          <p>Scan with your phone's camera to open the creator's own page. Smart Kitchen Hub stays open here.</p>
          <p className="qr-url"><strong>Address</strong> {payload ?? url}</p>
          <dl className="attribution">
            {source.creator && <><dt>Creator</dt><dd>{source.creator}</dd></>}
            {source.publisher && <><dt>Publisher</dt><dd>{source.publisher}</dd></>}
            <dt>Provider</dt><dd>{source.name}</dd>
            {source.license && <><dt>Licence</dt><dd>{source.license}{source.license_url ? ` (${source.license_url})` : ''}</dd></>}
          </dl>
        </div>
      </div>
    </Sheet>
  )
}
