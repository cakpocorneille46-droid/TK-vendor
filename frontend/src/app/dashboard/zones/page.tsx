import type { Metadata } from 'next';
import { Title } from '@/components/dashboard/title';
import { NewZone, ZoneTools } from '@/components/dashboard/zone-forms';
import { loadZones } from '@/lib/dashboard';
import { number } from '@/lib/format';

export const metadata: Metadata = { title: 'WiFi zones' };

export default async function ZonesPage() {
  const zones = await loadZones();
  const host = zones[0] && new URL(zones[0].purchase_url).hostname;
  return (
    <main className="pg">
      <Title title="WiFi zones" text="Chaque zone a ses tarifs, son stock et sa page de vente." />
      {zones.map((zone) => (
        <section className="cd" key={zone.public_id}>
          <div className="hd">
            <div className="t"><h2>{zone.name}</h2><span>{zone.area}, {zone.city} · {zone.plans_count} tarif{zone.plans_count > 1 ? 's' : ''} · {number(zone.sellable_tickets)} ticket{zone.sellable_tickets > 1 ? 's' : ''} en stock</span></div>
            <span className={`sx${zone.is_active ? '' : ' n'}`}>{zone.is_active ? 'Vente ouverte' : 'Vente fermée'}</span>
          </div>
          <ZoneTools zone={zone} />
        </section>
      ))}
      <section className="r2">
        <div className="cd" id="nouvelle"><h2>{zones.length ? 'Ajouter une zone' : 'Créer votre première zone'}</h2><NewZone /></div>
        {host && (
          <div className="cd">
            <h2>Installer le bouton d’achat</h2>
            <ol className="how">
              <li>Cliquez sur « Copier le bouton » de la zone.</li>
              <li>Collez-le dans la page de connexion de votre routeur MikroTik (fichier <b>login.html</b>).</li>
              <li>Dans <b>IP → Hotspot → Walled Garden</b>, autorisez <b>{host}</b> : le client doit pouvoir l’ouvrir avant d’être connecté.</li>
              <li>Testez avec un téléphone qui n’a pas de ticket.</li>
            </ol>
          </div>
        )}
      </section>
    </main>
  );
}
