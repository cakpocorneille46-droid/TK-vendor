import type { Metadata } from 'next';
import Link from 'next/link';
import { randomUUID } from 'node:crypto';
import { Overview } from '@/components/dashboard/overview';
import { Title } from '@/components/dashboard/title';
import { load, loadBalance, one, query, zoneContext, type SearchParams } from '@/lib/dashboard';
import type { Page, Payout, Sale, SalesSummary, StockLine } from '@/lib/types';

export const metadata: Metadata = { title: 'Vue d’ensemble' };

const PERIODS = [7, 30, 90];

export default async function DashboardPage({ searchParams }: { searchParams: SearchParams }) {
  const wanted = Number(one((await searchParams).jours));
  const days = PERIODS.includes(wanted) ? wanted : 7;
  const { zones, zone } = await zoneContext();

  if (!zones.length) {
    return (
      <main className="pg">
        <Title title="Bienvenue." text="Trois étapes avant votre première vente." />
        <ol className="cd steps3">
          <li><b>Créez votre WiFi zone</b><span>Son nom et l’endroit où elle se trouve.</span></li>
          <li><b>Ajoutez vos tarifs</b><span>Par exemple 1 heure à 200 FCFA.</span></li>
          <li><b>Importez vos tickets</b><span>Le fichier CSV exporté de Mikhmon.</span></li>
        </ol>
        <div><Link className="cta w" href="/dashboard/zones#nouvelle">Créer ma WiFi zone</Link></div>
      </main>
    );
  }

  const zoneId = zone?.public_id;
  const shown = zone ? [zone] : zones;
  const [summary, sales, balance, payouts, stocks] = await Promise.all([
    load<SalesSummary>(`/v1/sales/summary/${query({ days, zone: zoneId })}`),
    load<Page<Sale>>(`/v1/sales/${query({ zone: zoneId, page_size: 6 })}`),
    loadBalance(),
    load<Page<Payout>>('/v1/payouts/?page_size=4'),
    Promise.all(shown.map(async (z) => ({ zone: z, lines: await load<StockLine[]>(`/v1/catalog/zones/${z.public_id}/stock/`) }))),
  ]);
  return <Overview {...{ summary, balance, stocks, days, periods: PERIODS, zone }} sales={sales.results} payouts={payouts.results} requestKey={randomUUID()} />;
}
