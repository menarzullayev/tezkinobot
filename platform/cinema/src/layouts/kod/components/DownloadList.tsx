import type { CatalogMediaFile } from '../../../lib/api'
import { formatFileSize } from '../../../lib/format'
import { qualityBadge } from '../lib/tone'

interface DownloadListProps {
    files: CatalogMediaFile[]
    /** Public code the bot resolves on `?start=` — the same number printed on the ticket. */
    startCode: string | number
}

// Bot username for the download deep-link. Configurable per deploy, safe fallback otherwise.
const BOT_USERNAME = (import.meta.env.VITE_BOT_USERNAME as string | undefined) ?? 'tezkinotopbot'

/**
 * "Yuklab olish" — each media file links out to the Telegram bot deep-link
 * (https://t.me/<bot>?start=<code>), where the file is actually delivered. There is no public
 * direct-download URL, so every row is a Telegram hand-off carrying the code, not an inline
 * download. That is the same code printed on the ticket above — the funnel continues, unbroken.
 */
export default function DownloadList({ files, startCode }: DownloadListProps) {
    if (files.length === 0) return null
    const deepLink = `https://t.me/${BOT_USERNAME}?start=${encodeURIComponent(String(startCode))}`

    return (
        <section className="sect">
            <div className="sect__head">
                <h2 className="sect__title">Yuklab olish</h2>
                <span className="sect__note">Botga kod bilan o‘tadi</span>
            </div>

            <div className="dls">
                {files.map((file) => (
                    <a key={file.id} className="dl" href={deepLink} target="_blank" rel="noopener noreferrer">
                        <span className="dl__q">{qualityBadge(file.file_type)}</span>
                        <span className="dl__name">{file.file_name || file.file_type.toUpperCase()}</span>
                        <span className="dl__size">{formatFileSize(file.file_size)}</span>
                        <span className="dl__go" aria-hidden="true">
                            ▸
                        </span>
                    </a>
                ))}

                <a className="dl dl--tg" href={deepLink} target="_blank" rel="noopener noreferrer">
                    <span className="dl__q">TG</span>
                    <span className="dl__name">Telegram orqali yuklab olish</span>
                    <span className="dl__size" />
                    <span className="dl__go" aria-hidden="true">
                        ▸
                    </span>
                </a>
            </div>
        </section>
    )
}
