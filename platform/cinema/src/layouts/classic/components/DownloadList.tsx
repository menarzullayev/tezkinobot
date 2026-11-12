import type { CatalogMediaFile } from '../../../lib/api'
import { formatFileSize } from '../../../lib/format'
import { qualityBadge } from '../../../lib/tone'

interface DownloadListProps {
    files: CatalogMediaFile[]
    /** Public code the bot resolves on `?start=` — custom_code when set, else numeric_id. */
    startCode: string | number
}

// Bot username for the download deep-link. Configurable per deploy, safe fallback otherwise.
const BOT_USERNAME = (import.meta.env.VITE_BOT_USERNAME as string | undefined) ?? 'tezkinotopbot'

const DownloadIcon = () => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M12 4v11m0 0 4-4m-4 4-4-4M5 20h14" />
    </svg>
)

/**
 * "Yuklab olish" — each media file links out to the Telegram bot deep-link
 * (https://t.me/<bot>?start=<code>), where the actual file is delivered. There is no
 * public direct-download URL, so the row is a Telegram hand-off, not an inline download.
 */
export default function DownloadList({ files, startCode }: DownloadListProps) {
    if (files.length === 0) return null
    const deepLink = `https://t.me/${BOT_USERNAME}?start=${encodeURIComponent(String(startCode))}`

    return (
        <section className="tsection dls">
            <div className="tsection__head">
                <h2 className="tsection__title">Yuklab olish</h2>
            </div>

            <div className="dls__card">
                {files.map((file) => (
                    <a key={file.id} className="dl-row" href={deepLink} target="_blank" rel="noopener noreferrer">
                        <span className="dl-row__left">
                            <span className="dl-badge">{qualityBadge(file.file_type)}</span>
                            <span className="dl-name">{file.file_name || file.file_type.toUpperCase()}</span>
                        </span>
                        <span className="dl-row__right">
                            {formatFileSize(file.file_size) && (
                                <span className="dl-size">{formatFileSize(file.file_size)}</span>
                            )}
                            <span className="dl-icon" aria-hidden="true">
                                <DownloadIcon />
                            </span>
                        </span>
                    </a>
                ))}

                <a className="dl-row dl-tg" href={deepLink} target="_blank" rel="noopener noreferrer">
                    <span className="dl-row__left">
                        <span className="dl-tg__mark" aria-hidden="true">
                            <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor">
                                <path d="M21.9 4.3 2.6 11.7c-1 .4-1 1.8.1 2.1l4.9 1.5 1.9 5.7c.3.8 1.3 1 1.9.3l2.6-2.7 4.9 3.6c.7.5 1.6.1 1.8-.7L23 5.5c.2-.9-.5-1.6-1.1-1.2z" />
                            </svg>
                        </span>
                        <span className="dl-name">Telegram orqali yuklab olish</span>
                    </span>
                    <span className="dl-row__right dl-tg__chev" aria-hidden="true">
                        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                            <path d="M9 6l6 6-6 6" />
                        </svg>
                    </span>
                </a>
            </div>
        </section>
    )
}
