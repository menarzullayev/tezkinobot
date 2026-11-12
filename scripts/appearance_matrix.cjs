// Appearance matrix (docs/design/2026-11-13-appearance-system.md §2.3): every layout x skin x mode x page.
// Needs a running cinema dev server + API (see VITE_PROXY_TARGET) and playwright-core with a Chromium:
//   PLAYWRIGHT_CORE=<path to playwright-core> CHROME=<path to chrome.exe> API=http://127.0.0.1:8010 \n//   node scripts/appearance_matrix.cjs <outdir> [baseUrl=http://localhost:5190] [layouts] [skins] [modes] [pages] [width]
// Real app (no harness): sets localStorage tezkino.appearance / tezkino.theme, loads each page, records console
// errors, page errors, horizontal overflow and a "blank page" check, saves a screenshot per combination.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core')
const fs = require('fs')
const CHROME = process.env.CHROME || undefined
const API = process.env.API || 'http://127.0.0.1:8010'
const ALL_LAYOUTS = 'classic,afisha,kod,arxiv'
const ALL_SKINS = 'native,dashboard,swiss,flat,material,editorial,neobrutalism,terminal,glass,neumorphism,clay,aurora,skeuomorphism'
const [outdir, base = 'http://localhost:5190', layouts = ALL_LAYOUTS, skins = ALL_SKINS, modes = 'light,dark', pages = 'home,search,title,favorites', width = '1280'] = process.argv.slice(2)
const PATHS = { home: '/', search: '/search?q=film', title: '/title/400', favorites: '/favorites', code: '/code/17854' }

;(async () => {
    fs.mkdirSync(outdir, { recursive: true })
    const items = (await (await fetch(API + '/api/catalog?limit=12')).json()).items
    const favs = items.slice(0, 8).map((i) => ({ id: i.id, title: i.title, content_type: i.content_type, genre: i.genre, release_year: i.release_year, rating: i.rating, poster_url: i.poster_url, thumbnail_file_id: i.thumbnail_file_id, numeric_id: i.numeric_id, custom_code: i.custom_code, addedAt: Date.now() }))
    const browser = await chromium.launch(CHROME ? { executablePath: CHROME, headless: true } : { headless: true })
    const ctx = await browser.newContext({ viewport: { width: +width, height: 800 }, reducedMotion: 'reduce' })
    const rows = []
    for (const layout of layouts.split(',')) {
        for (const skin of skins.split(',')) {
            for (const mode of modes.split(',')) {
                for (const pg of pages.split(',')) {
                    const p = await ctx.newPage()
                    const errs = []
                    p.on('console', (m) => { if (m.type() === 'error' && !/404|Failed to load resource/.test(m.text())) errs.push(m.text().slice(0, 160)) })
                    p.on('pageerror', (e) => errs.push('PAGEERR ' + String(e).slice(0, 160)))
                    await p.addInitScript(([lay, sk, md, fv]) => {
                        try {
                            localStorage.setItem('tezkino.appearance', JSON.stringify({ layout: lay, skin: sk }))
                            localStorage.setItem('tezkino.theme', md)
                            if (!localStorage.getItem('seeded')) { localStorage.setItem('tezkino.favorites', JSON.stringify(fv)); localStorage.setItem('seeded', '1') }
                        } catch (e) { /* ignore */ }
                    }, [layout, skin, mode, favs])
                    let note = ''
                    try {
                        await p.goto(base + PATHS[pg], { waitUntil: 'networkidle', timeout: 20000 })
                        await p.waitForTimeout(350)
                        const m = await p.evaluate(() => ({
                            layout: document.documentElement.dataset.layout,
                            skin: document.documentElement.dataset.skin,
                            overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
                            textLen: (document.body.innerText || '').trim().length,
                            bodyBg: getComputedStyle(document.body).backgroundColor,
                            htmlBg: getComputedStyle(document.documentElement).backgroundColor,
                            fg: getComputedStyle(document.body).color,
                        }))
                        if (m.layout !== layout || m.skin !== skin) note += ` ATTR(${m.layout}/${m.skin})`
                        if (m.overflow) note += ' OVERFLOW-X'
                        if (m.textLen < 40) note += ' BLANK'
                        if (errs.length) note += ' ERR:' + errs[0]
                        const bg = m.bodyBg === 'rgba(0, 0, 0, 0)' ? m.htmlBg : m.bodyBg
                        if (bg === m.fg) note += ' FG==BG'
                        await p.screenshot({ path: `${outdir}/${layout}__${skin}__${mode}__${pg}.png` })
                    } catch (e) { note += ' EXC:' + String(e).slice(0, 100) }
                    rows.push({ layout, skin, mode, pg, note: note.trim() })
                    if (note) console.log(`${layout} ${skin} ${mode} ${pg}:${note}`)
                    await p.close()
                }
            }
        }
    }
    await browser.close()
    const bad = rows.filter((r) => r.note)
    fs.writeFileSync(`${outdir}/report.json`, JSON.stringify(rows, null, 1))
    console.log(`DONE ${rows.length} combos, ${bad.length} flagged`)
})()
