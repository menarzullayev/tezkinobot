/**
 * Layout CSS scoping (docs/design/2026-11-13-appearance-system.md §1.2).
 *
 * Every stylesheet under src/layouts/<id>/ is rewritten at build time so all of its selectors only match while
 * <html data-layout="<id>"> is set. That lets four complete layouts live in one app without leaking into each
 * other after a switch.
 *
 *  - `:root` / `html`                      become the scope itself
 *  - `body`                                becomes a descendant of the scope
 *  - html-level attribute selectors such as `[data-theme='dark']` or `:root[data-theme=…]` are merged into the scope
 *  - every other selector is prefixed with the scope
 *  - every @keyframes name gets an `<id>-` prefix; `animation` / `animation-name` references follow
 */

const LAYOUT_DIR = /[\\/]src[\\/]layouts[\\/]([a-z0-9-]+)[\\/]/

export function scopeSelector(selector: string, scope: string): string {
    const s = selector.trim()
    if (s === ':root' || s === 'html') return scope
    if (/^(:root|html)(?=[[:.])/.test(s)) return scope + s.replace(/^(:root|html)/, '')
    if (/^\[data-(theme|skin|layout)/.test(s)) return scope + s
    if (s === 'body') return `${scope} body`
    return `${scope} ${s}`
}

interface Node {
    type: string
    name?: string
    params?: string
    parent?: Node
    selectors?: string[]
    value?: string
    __scoped?: boolean
    walkAtRules: (re: RegExp, cb: (n: Node) => void) => void
    walkRules: (cb: (n: Node) => void) => void
    walkDecls: (re: RegExp, cb: (n: Node) => void) => void
}

export const layoutScope = {
    postcssPlugin: 'tezkino-layout-scope',
    Once(root: Node, { result }: { result: { opts?: { from?: string } } }): void {
        const from = result.opts?.from ?? ''
        const match = LAYOUT_DIR.exec(from)
        if (!match) return
        const id = match[1]
        const scope = `html[data-layout="${id}"]`

        const frames = new Map<string, string>()
        root.walkAtRules(/keyframes$/, (at) => {
            const renamed = `${id}-${at.params}`
            frames.set(at.params as string, renamed)
            at.params = renamed
        })

        root.walkRules((rule) => {
            const parent = rule.parent
            if (parent && parent.type === 'atrule' && /keyframes$/.test(parent.name ?? '')) return
            if (rule.__scoped) return
            rule.selectors = (rule.selectors ?? []).map((sel) => scopeSelector(sel, scope))
            rule.__scoped = true
        })

        if (frames.size > 0) {
            root.walkDecls(/^animation(-name)?$/, (decl) => {
                let value = decl.value ?? ''
                for (const [old, renamed] of frames) {
                    value = value.replace(new RegExp(`(^|[\\s,])${old}(?=[\\s,;]|$)`, 'g'), `$1${renamed}`)
                }
                decl.value = value
            })
        }
    },
}
