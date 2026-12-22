'use client';

import { useRouter } from 'next/navigation';
import { startTransition } from 'react';

export default function DashboardError({ reset }: { reset: () => void }) {
  const router = useRouter();
  return (
    <main className="pg"><div className="cd">
      <h2>Cette page n’a pas pu se charger</h2>
      <p className="mu">Le service ne répond pas pour le moment. Vos données ne sont pas perdues.</p>
      <button type="button" className="btn" onClick={() => startTransition(() => { router.refresh(); reset(); })}>Réessayer</button>
    </div></main>
  );
}
