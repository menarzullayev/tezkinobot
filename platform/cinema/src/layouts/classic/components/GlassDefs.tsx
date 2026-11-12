import { GLASS_BEVEL_MAP } from '../../../lib/glassBevel'

/**
 * SVG filter definitions for the Liquid Glass material.
 *
 * Rendered once, at the app root. Only Chromium exposes SVG filters to
 * `backdrop-filter`, so `glass.css` gates both filters behind an `@supports`
 * query — everywhere else the frost, rim and sheen carry the look unaided and
 * this element is simply inert.
 *
 * Two lenses, because a single displacement map cannot fit every shape:
 *
 *   #tlg-lens   Low-frequency fractal noise. Gives wide surfaces (top bar,
 *               sheets, sidebars) the slow organic waver that separates Liquid
 *               Glass from flat glassmorphism. Shape-independent, so it can
 *               stretch to any size without artefacts.
 *
 *   #tlg-bevel  A ray-traced squircle lip (see lib/glassBevel.ts). Bends the
 *               backdrop outward at the rim the way a real lens does. Only
 *               correct on square-ish controls, since the map is stretched to
 *               the element box — apply it to circles and icon buttons, never
 *               to a wide bar.
 */
export function GlassDefs() {
    return (
        <svg className="glass-defs" width="0" height="0" aria-hidden="true" focusable="false">
            <defs>
                <filter
                    id="tlg-lens"
                    x="0%"
                    y="0%"
                    width="100%"
                    height="100%"
                    colorInterpolationFilters="sRGB"
                >
                    <feTurbulence
                        type="fractalNoise"
                        baseFrequency="0.005 0.011"
                        numOctaves={2}
                        seed={7}
                        result="noise"
                    />
                    <feGaussianBlur in="noise" stdDeviation={3} result="soft" />
                    <feDisplacementMap
                        in="SourceGraphic"
                        in2="soft"
                        scale={7}
                        xChannelSelector="R"
                        yChannelSelector="G"
                    />
                </filter>

                <filter
                    id="tlg-bevel"
                    x="0%"
                    y="0%"
                    width="100%"
                    height="100%"
                    colorInterpolationFilters="sRGB"
                >
                    <feImage
                        href={GLASS_BEVEL_MAP}
                        preserveAspectRatio="none"
                        x="0%"
                        y="0%"
                        width="100%"
                        height="100%"
                        result="map"
                    />
                    {/* 12px of travel reads as a lens on the 44px FAB and stays gentle on
                        the 76px play button; much more and the rim smears. */}
                    <feDisplacementMap
                        in="SourceGraphic"
                        in2="map"
                        scale={12}
                        xChannelSelector="R"
                        yChannelSelector="G"
                    />
                </filter>
            </defs>
        </svg>
    )
}
