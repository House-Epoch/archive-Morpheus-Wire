import { createContext, useContext, useEffect, useState, type ImgHTMLAttributes, type VideoHTMLAttributes } from 'react';

/**
 * Media links are short-lived signed URLs. When one has expired, the picture or video asks for a fresh link to the same asset id
 * (GET /v2/projects/:id/assets/:assetId/url) and retries once; it never regenerates the media (PLAN-022 IA, wayfinding).
 */
export const AssetRefreshContext = createContext<((assetId: string) => Promise<string>) | null>(null);

const ASSET_ID = /\/assets\/([a-zA-Z0-9_-][a-zA-Z0-9_.-]*)(?:\?|$)/;
export const assetIdOf = (url: string | null | undefined) => (url ? ASSET_ID.exec(url)?.[1] ?? null : null);

function useFreshSrc(src: string | undefined, assetId?: string | null) {
  const refresh = useContext(AssetRefreshContext);
  const [current, setCurrent] = useState(src);
  const [tried, setTried] = useState(false);
  useEffect(() => { setCurrent(src); setTried(false); }, [src]);
  const onError = () => {
    const id = assetId ?? assetIdOf(src);
    if (tried || !refresh || !id) return;
    setTried(true);
    refresh(id).then(setCurrent, () => undefined);
  };
  return { src: current, onError };
}

export function FreshImg({ assetId, src, ...rest }: ImgHTMLAttributes<HTMLImageElement> & { assetId?: string | null }) {
  const fresh = useFreshSrc(src, assetId);
  return <img {...rest} src={fresh.src} onError={e => { fresh.onError(); rest.onError?.(e); }} />;
}

export function FreshVideo({ assetId, src, ...rest }: VideoHTMLAttributes<HTMLVideoElement> & { assetId?: string | null }) {
  const fresh = useFreshSrc(src, assetId);
  return <video {...rest} src={fresh.src} onError={e => { fresh.onError(); rest.onError?.(e); }} />;
}
