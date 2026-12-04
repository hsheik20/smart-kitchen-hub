/** `?mode=kiosk` is how the Pi's browser launches the app: maximized app window, no bezel, no preview toggle. */
export const isKiosk = () => new URLSearchParams(window.location.search).get('mode') === 'kiosk'
