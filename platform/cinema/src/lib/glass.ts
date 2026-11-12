/**
 * Liquid Glass — specular light source tracking.
 *
 * On Apple's platforms the highlight on a glass control moves as the device
 * tilts, which is what makes the material feel physical rather than painted.
 * A browser has no gyroscope to lean on for desktop, so the pointer stands in
 * for the light: whichever glass surface the cursor is over gets `--glass-lx`
 * / `--glass-ly` pointed at it, and the radial sheen in glass.css follows.
 *
 * One delegated, passive listener for the whole document, coalesced into a
 * single rAF — the cost is one style write per frame on at most one element.
 *
 * Deliberately inert when it would be wrong or wasteful:
 *   · coarse pointers (touch) — there is no hover, and the sheen would stick
 *   · prefers-reduced-motion — the highlight is motion
 *   · prefers-reduced-transparency — there is no glass to light
 */

const SELECTOR = '[data-glass]'

let frame = 0
let queued: { x: number; y: number } | null = null
let lit: HTMLElement | null = null
let stop: (() => void) | null = null

function clear(): void {
    if (!lit) return
    lit.style.removeProperty('--glass-lx')
    lit.style.removeProperty('--glass-ly')
    lit = null
}

function paint(): void {
    frame = 0
    const point = queued
    queued = null
    if (!point) return

    const target = document.elementFromPoint(point.x, point.y)
    const surface = target instanceof Element ? target.closest<HTMLElement>(SELECTOR) : null

    if (!surface) {
        clear()
        return
    }

    if (surface !== lit) clear()
    lit = surface

    const box = surface.getBoundingClientRect()
    if (box.width === 0 || box.height === 0) return

    // Pull the source slightly above the surface so the sheen reads as a
    // reflection of a light beyond the glass, not a spotlight painted on it.
    const lx = ((point.x - box.left) / box.width) * 100
    const ly = ((point.y - box.top) / box.height) * 100 - 26

    surface.style.setProperty('--glass-lx', `${lx.toFixed(1)}%`)
    surface.style.setProperty('--glass-ly', `${ly.toFixed(1)}%`)
}

function onMove(event: PointerEvent): void {
    queued = { x: event.clientX, y: event.clientY }
    if (frame === 0) frame = requestAnimationFrame(paint)
}

function onLeave(): void {
    queued = null
    clear()
}

/**
 * Starts light tracking. Safe to call more than once; returns a teardown so
 * tests and hot reloads do not stack listeners.
 */
export function initGlass(): () => void {
    if (typeof window === 'undefined' || typeof document === 'undefined') return () => {}
    if (stop) return stop

    const wanted =
        window.matchMedia('(hover: hover) and (pointer: fine)').matches &&
        !window.matchMedia('(prefers-reduced-motion: reduce)').matches &&
        !window.matchMedia('(prefers-reduced-transparency: reduce)').matches

    if (!wanted) return () => {}

    document.addEventListener('pointermove', onMove, { passive: true })
    document.addEventListener('pointerleave', onLeave, { passive: true })
    window.addEventListener('blur', onLeave)

    stop = () => {
        document.removeEventListener('pointermove', onMove)
        document.removeEventListener('pointerleave', onLeave)
        window.removeEventListener('blur', onLeave)
        if (frame !== 0) cancelAnimationFrame(frame)
        frame = 0
        queued = null
        clear()
        stop = null
    }

    return stop
}
