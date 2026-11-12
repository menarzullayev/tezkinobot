import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { showBackButton } from "../../../lib/telegram";
import type { CatalogDetail, CatalogEpisode } from "../../../lib/api";
import { isNotFound } from "../../../lib/api";
import {
  cleanDurationText,
  cleanEpisodeBadge,
  formatRating,
  formatViews,
  languageLabel,
} from "../../../lib/format";
import {
  downloadStartCode,
  internalBridgeId,
  reelCode,
} from "../../../lib/contentCode";
import { recordProgress } from "../../../lib/resume";
import { toneForSeed } from "../../../lib/tone";
import CommentSection from "./CommentSection";
import DownloadList from "./DownloadList";
import EpisodeList from "./EpisodeList";
import ReportButton from "./ReportButton";
import SimilarRail from "./SimilarRail";
import TitleHero from "./TitleHero";
import WatchPlayer, { type WatchPlayerHandle } from "./WatchPlayer";

interface DetailViewProps {
  data: CatalogDetail | undefined;
  isPending: boolean;
  isError: boolean;
  error: unknown;
}

/** Group episodes by season, seasons and episodes both ascending. */
export function groupBySeason(
  episodes: CatalogEpisode[] | null | undefined,
): Array<[number, CatalogEpisode[]]> {
  const bySeason = new Map<number, CatalogEpisode[]>();
  for (const ep of episodes ?? []) {
    const list = bySeason.get(ep.season_number) ?? [];
    list.push(ep);
    bySeason.set(ep.season_number, list);
  }
  return [...bySeason.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(
      ([season, eps]) =>
        [season, eps.sort((a, b) => a.episode_number - b.episode_number)] as [
          number,
          CatalogEpisode[],
        ],
    );
}

/** Sticky dark header: back + Tezkino wordmark + dub label. No sidebar on this screen. */
function WatchHeader() {
  const navigate = useNavigate();
  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/");
  };
  // Wire Telegram's native BackButton to the same back action while this screen is mounted (no-op in a browser).
  useEffect(() => showBackButton(goBack), []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <header className="tscreen__head">
      <div className="tscreen__head-inner">
        <button type="button" className="tscreen__back" onClick={goBack}>
          <svg
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M15 5l-7 7 7 7" />
          </svg>
          Orqaga
        </button>
        <span className="tscreen__wordmark">
          <span className="tscreen__dot" aria-hidden="true" />
          <span className="tscreen__brand">Tezkino</span>
        </span>
        <span className="tscreen__dub">O‘zbek dublyaj</span>
      </div>
    </header>
  );
}

function Screen({ children }: { children: ReactNode }) {
  return (
    // The immersive screen is permanently dark, so every glass control inside it
    // switches to the Clear variant: dim for legibility rather than tint.
    <div className="tscreen" data-glass-context="media">
      <WatchHeader />
      {children}
    </div>
  );
}

function TitleSkeleton() {
  return (
    <div className="tscreen__body" aria-hidden="true">
      <div className="thero thero--skel">
        <div className="thero__inner">
          <div className="skeleton thero__poster" />
          <div className="thero__main">
            <div
              className="skeleton skeleton--line"
              style={{ width: "60%", height: 40 }}
            />
            <div
              className="skeleton skeleton--line"
              style={{ width: "35%", marginTop: 18 }}
            />
            <div
              className="skeleton skeleton--line"
              style={{ marginTop: 26 }}
            />
            <div className="skeleton skeleton--line" />
            <div className="skeleton skeleton--line short" />
          </div>
        </div>
      </div>
    </div>
  );
}

/** Facts card — only rows backed by real data (no runtime / subtitle fabrication). */
function FactsCard({ data }: { data: CatalogDetail }) {
  const props = (data.properties ?? {}) as Record<string, unknown>;
  const rows: Array<[string, string]> = [];
  if (data.genre) rows.push(["Janr", data.genre]);
  const genresRu = Array.isArray(props.genres_ru)
    ? (props.genres_ru as string[]).filter(Boolean).join(", ")
    : "";
  if (genresRu) rows.push(["Janr (asl)", genresRu]);
  if (typeof props.director === "string" && props.director)
    rows.push(["Rejissyor", props.director]);
  const actors = Array.isArray(props.actors)
    ? (props.actors as string[]).filter(Boolean).slice(0, 12).join(", ")
    : "";
  if (actors) rows.push(["Aktyorlar", actors]);
  const duration = cleanDurationText(
    typeof props.duration_text === "string" ? props.duration_text : null,
  );
  if (duration) rows.push(["Davomiyligi", duration]);
  const episodeBadge = cleanEpisodeBadge(
    typeof props.episode_badge === "string" ? props.episode_badge : null,
  );
  if (episodeBadge) rows.push(["Holat", episodeBadge]);
  if (data.country) rows.push(["Mamlakat", data.country]);
  if (data.release_year != null) rows.push(["Yil", String(data.release_year)]);
  rows.push(["Ovoz", languageLabel(data.language)]);
  const likes = typeof props.likes === "number" ? props.likes : null;
  const dislikes = typeof props.dislikes === "number" ? props.dislikes : null;
  if (likes != null || dislikes != null) {
    rows.push(["Manba bahosi", `+${likes ?? 0} / −${dislikes ?? 0}`]);
  }
  rows.push(["Kod", reelCode(data)]);
  const bridgeId = internalBridgeId(data);
  if (bridgeId) rows.push(["ID", bridgeId]);
  rows.push(["Ko‘rishlar", `${formatViews(data.views_count)} marta`]);
  if (data.rating !== null && !Number.isNaN(data.rating))
    rows.push(["Reyting", `★ ${formatRating(data.rating)}`]);

  return (
    <div className="tfacts">
      {rows.map(([k, v]) => (
        <div className="tfacts__row" key={k}>
          <span className="tfacts__k">{k}</span>
          <span className="tfacts__v">{v}</span>
        </div>
      ))}
    </div>
  );
}

/** Immersive dark title screen: hero + inline player + episodes + downloads + similar. */
export default function DetailView({
  data,
  isPending,
  isError,
  error,
}: DetailViewProps) {
  const seasons = useMemo(
    () => (data ? groupBySeason(data.episodes ?? []) : []),
    [data],
  );
  const playerRef = useRef<WatchPlayerHandle>(null);
  const playerSectionRef = useRef<HTMLDivElement>(null);
  const downloadsRef = useRef<HTMLDivElement>(null);

  if (isPending) {
    return (
      <Screen>
        <TitleSkeleton />
      </Screen>
    );
  }

  if (isError || !data) {
    const notFound = isNotFound(error);
    return (
      <Screen>
        <div className="tscreen__body">
          <div className="tstate">
            <div className="tstate__emoji" aria-hidden="true">
              {notFound ? "🔍" : "😕"}
            </div>
            <h2 className="tstate__title">
              {notFound ? "Kontent topilmadi" : "Yuklashda xatolik"}
            </h2>
            <p className="tstate__text">
              {notFound
                ? "Bunday film yoki kod mavjud emas. Katalogdan tanlab ko'ring."
                : "Ma'lumotni yuklab bo'lmadi. Birozdan so'ng qayta urinib ko'ring."}
            </p>
            <button
              type="button"
              className="tcta tcta--primary"
              onClick={() => (window.location.href = "/")}
            >
              Bosh sahifa
            </button>
          </div>
        </div>
      </Screen>
    );
  }

  const isEpisodic =
    data.content_type === "series" || data.content_type === "cartoon";
  const mediaFiles = data.media_files ?? [];
  const hasDownloads = mediaFiles.length > 0;

  const handleWatch = () => {
    // Embed player on this page; immersive `/watch/:id` remains available via deep links / fullscreen.
    playerSectionRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
    playerRef.current?.play();
  };
  const handleDownload = () => {
    downloadsRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "start",
    });
  };

  return (
    <Screen>
      <TitleHero
        data={data}
        onWatch={handleWatch}
        onDownload={handleDownload}
        hasDownloads={hasDownloads}
      />

      <div className="tscreen__body">
        <section className="tsection" ref={playerSectionRef}>
          <div className="tsection__head">
            <h2 className="tsection__title">Onlayn ko‘rish</h2>
            {data.is_watchable && data.watch_id && (
              <Link
                to={`/watch/${data.id}`}
                target="_blank"
                rel="noopener noreferrer"
                className="tsection__link"
              >
                Alohida tabda ochish
                <svg
                  width="14"
                  height="14"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M14 3h7v7" />
                  <path d="M10 14 21 3" />
                  <path d="M21 14v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h6" />
                </svg>
              </Link>
            )}
          </div>
          <div className="tplayer-wide">
            <WatchPlayer
              ref={playerRef}
              titleId={data.id}
              watchId={data.watch_id ?? null}
              isWatchable={Boolean(data.is_watchable)}
              tone={toneForSeed(data.id)}
              posterUrl={data.poster_url ?? null}
              availableQualities={data.available_qualities}
              forceHls={
                data.watch_id === "live-zortv" ||
                data.custom_code === "live-zortv"
              }
              onProgress={(pos, dur) =>
                recordProgress(data, pos, dur, Date.now())
              }
            />
          </div>
        </section>

        <section className="tsection">
          <div className="tsection__head">
            <h2 className="tsection__title">Ma’lumot</h2>
          </div>
          <FactsCard data={data} />
        </section>

        {isEpisodic && seasons.length > 0 && (
          <EpisodeList seasons={seasons} onPlay={handleWatch} />
        )}

        {Array.isArray(data.properties?.screenshots) &&
          (data.properties.screenshots as string[]).length > 0 && (
            <section className="tsection">
              <div className="tsection__head">
                <h2 className="tsection__title">Kadrlar</h2>
              </div>
              <div className="rail">
                {(data.properties.screenshots as string[])
                  .slice(0, 8)
                  .map((src) => (
                    <div key={src} className="rail__item">
                      <img
                        src={src}
                        alt=""
                        loading="lazy"
                        style={{
                          width: "100%",
                          aspectRatio: "16 / 9",
                          objectFit: "cover",
                          borderRadius: 8,
                        }}
                      />
                    </div>
                  ))}
              </div>
            </section>
          )}

        <div ref={downloadsRef} style={{ scrollMarginTop: 80 }}>
          <DownloadList
            files={mediaFiles}
            startCode={downloadStartCode(data)}
          />
        </div>

        <CommentSection
          contentId={data.id}
          initialCount={data.comments_count ?? 0}
        />

        {data.genre && <SimilarRail data={data} />}

        <div className="tscreen__report">
          <ReportButton numericId={data.numeric_id} />
        </div>
      </div>
    </Screen>
  );
}
