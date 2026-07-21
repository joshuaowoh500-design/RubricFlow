"use client";

import type { MediaConfiguration, MediaItem } from "@rubricflow/types";
import { useRef, useState } from "react";

export function MediaViewer({ media }: { media: MediaConfiguration }) {
  const sideBySide = media.layout === "side_by_side" || media.layout === "preference_pair";
  return (
    <section aria-label="Task media" className="space-y-4">
      <div className={sideBySide ? "grid gap-4 xl:grid-cols-2" : "space-y-4"}>
        {media.items.map((item) => (
          <MediaItemView item={item} key={item.id} />
        ))}
      </div>
    </section>
  );
}

function MediaItemView({ item }: { item: MediaItem }) {
  const [failed, setFailed] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const mediaRef = useRef<HTMLMediaElement | null>(null);

  function setPlaybackRate(rate: number) {
    if (mediaRef.current) mediaRef.current.playbackRate = rate;
  }

  return (
    <article className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/60">
      <header className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
        <div>
          <h3 className="font-medium text-slate-100">{item.label}</h3>
          <p className="text-xs text-slate-400">
            {[item.role, item.language].filter(Boolean).join(" · ") || item.media_type}
          </p>
        </div>
        {item.media_type === "image" ? (
          <button
            className="rounded-md border border-slate-700 px-2 py-1 text-xs hover:bg-slate-800"
            onClick={() => setZoomed((value) => !value)}
            type="button"
          >
            {zoomed ? "Fit image" : "Zoom image"}
          </button>
        ) : null}
      </header>
      <div className="p-4">
        {failed ? (
          <p className="rounded-lg border border-rose-900 bg-rose-950/30 p-4 text-sm text-rose-200" role="alert">
            This media could not be loaded. Try again or reject the task if it cannot be evaluated.
          </p>
        ) : null}
        {!failed && item.media_type === "text" ? (
          <div>
            <pre className="max-h-[65vh] whitespace-pre-wrap break-words font-sans text-sm leading-6 text-slate-200">
              {item.text}
            </pre>
            {item.copy_allowed ? (
              <button
                className="mt-4 rounded-md border border-slate-700 px-3 py-1.5 text-xs hover:bg-slate-800"
                onClick={() => item.text && navigator.clipboard?.writeText(item.text)}
                type="button"
              >
                Copy text
              </button>
            ) : null}
          </div>
        ) : null}
        {!failed && item.media_type === "image" && item.url ? (
          <div className="space-y-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              alt={item.alt_text || item.label}
              className={zoomed ? "max-w-none" : "max-h-[65vh] w-full object-contain"}
              onError={() => setFailed(true)}
              src={item.url}
            />
            <a className="text-xs text-sky-400 hover:underline" href={item.url} rel="noreferrer" target="_blank">
              Open larger view
            </a>
          </div>
        ) : null}
        {!failed && item.media_type === "video" && item.url ? (
          <MediaPlayback
            kind="video"
            label={item.label}
            mediaRef={mediaRef}
            onError={() => setFailed(true)}
            onRateChange={setPlaybackRate}
            url={item.url}
          />
        ) : null}
        {!failed && item.media_type === "audio" && item.url ? (
          <MediaPlayback
            kind="audio"
            label={item.label}
            mediaRef={mediaRef}
            onError={() => setFailed(true)}
            onRateChange={setPlaybackRate}
            url={item.url}
          />
        ) : null}
      </div>
    </article>
  );
}

function MediaPlayback({
  kind,
  label,
  mediaRef,
  onError,
  onRateChange,
  url,
}: {
  kind: "audio" | "video";
  label: string;
  mediaRef: React.MutableRefObject<HTMLMediaElement | null>;
  onError: () => void;
  onRateChange: (rate: number) => void;
  url: string;
}) {
  return (
    <div className="space-y-3">
      {kind === "video" ? (
        <video
          aria-label={label}
          className="max-h-[65vh] w-full bg-black"
          controls
          onError={onError}
          preload="metadata"
          ref={(node) => {
            mediaRef.current = node;
          }}
          src={url}
        />
      ) : (
        <audio
          aria-label={label}
          className="w-full"
          controls
          onError={onError}
          preload="metadata"
          ref={(node) => {
            mediaRef.current = node;
          }}
          src={url}
        />
      )}
      <label className="flex items-center gap-2 text-xs text-slate-400">
        Playback speed
        <select
          aria-label={`${label} playback speed`}
          className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
          defaultValue="1"
          onChange={(event) => onRateChange(Number(event.target.value))}
        >
          <option value="0.5">0.5×</option>
          <option value="0.75">0.75×</option>
          <option value="1">1×</option>
          <option value="1.25">1.25×</option>
          <option value="1.5">1.5×</option>
          <option value="2">2×</option>
        </select>
      </label>
    </div>
  );
}
