import { useEffect, useState } from 'react';

/** The chat sends only the id and the label; the image address is built here, never written into the chat. */
export type ExploreImage = { id: string; label: string };

const exploreUrl = (id: string) => '/studio-api/explore/' + encodeURIComponent(id);

/** Loads one explore image with the person's token; the blob URL is released when the card goes away. */
function ExploreTile({ token, image }: { token: string; image: ExploreImage }) {
  const [src, setSrc] = useState('');
  useEffect(() => {
    let url = '', live = true;
    fetch(exploreUrl(image.id), { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store' })
      .then(r => { if (!r.ok) throw Error('file'); return r.blob(); })
      .then(b => { if (live) { url = URL.createObjectURL(b); setSrc(url); } })
      .catch(() => undefined);
    return () => { live = false; if (url) URL.revokeObjectURL(url); setSrc(''); };
  }, [token, image.id]);

  return (
    <figure data-testid="explore-image" style={{ margin: 0, minWidth: 0 }}>
      {src ? <img src={src} alt={image.label} style={{ width: '100%', height: 'auto', display: 'block', borderRadius: 8 }} /> : <div aria-hidden="true" style={{ aspectRatio: '1 / 1', borderRadius: 8, background: 'rgba(170, 186, 230, 0.08)' }} />}
      <figcaption style={{ marginTop: 6, fontSize: 13, lineHeight: 1.4 }}>{image.label}</figcaption>
    </figure>
  );
}

/** Example film look options the chat offered. Shown only; the person answers in the chat. */
export function ExploreCard({ token, images }: { token: string; images: ExploreImage[] }) {
  const shown = images.slice(0, 4);
  return (
    <div className="st-approve st-image-card" data-testid="explore-card">
      <div className="st-card-head"><strong>Look options</strong></div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 10, marginTop: 8 }}>
        {shown.map(img => <ExploreTile key={img.id} token={token} image={img} />)}
      </div>
      <small className="st-image-caption">Example only</small>
    </div>
  );
}
