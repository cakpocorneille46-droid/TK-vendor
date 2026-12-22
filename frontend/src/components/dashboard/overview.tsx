import Link from 'next/link';
import { ChartNoAxesCombined, Coins, TicketCheck, Tickets, TriangleAlert } from 'lucide-react';
import { NETWORK_COLORS, currencyLabel, day, duration, money, networkName, number, percent } from '@/lib/format';
import type { Balance, Payout, Sale, SalesSummary, StockLine, Zone } from '@/lib/types';
import { Ic } from './ic';
import { PayoutRows } from './payout-rows';
import { SalesRows } from './sales-rows';
import { Title } from './title';
import { WithdrawCard } from './withdraw-card';

const LOW_STOCK = 10;

type Props = {
  summary: SalesSummary; balance: Balance; sales: Sale[]; payouts: Payout[]; days: number; periods: number[];
  stocks: { zone: Zone; lines: StockLine[] }[]; zone: Zone | null; requestKey: string;
};

/** Arrondit vers le haut à une graduation lisible : 1 700 -> 2 000. */
function ceiling(value: number) {
  if (value <= 0) return 1000;
  const power = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 5, 10].find((step) => step * power >= value) ?? 10) * power;
}

function change(now: number, before: number) {
  if (!before) return null;
  const value = Math.round(((now - before) / before) * 100);
  return `${value > 0 ? '+' : ''}${number(value)}\u00a0%`;
}

export function Overview({ summary, balance, sales, payouts, days, periods, stocks, zone, requestKey }: Props) {
  const { totals, previous, by_day: series } = summary;
  const { currency } = balance;
  const unit = currencyLabel(currency);
  const commission = Number(balance.commission_rate);
  const variation = change(totals.gross, previous.gross);
  const top = ceiling(Math.max(...series.map((d) => d.gross)));
  const every = Math.ceil(series.length / 7);
  const lines = stocks.flatMap(({ zone: z, lines: l }) => l.filter((line) => line.plan || line.available).map((line) => ({ ...line, zone: z })));
  const onSale = lines.reduce((sum, l) => sum + l.on_sale, 0);
  const low = lines.filter((l) => l.plan?.is_active && l.on_sale < LOW_STOCK).length;

  return (
    <main className="pg">
      <Title title="Votre activité, en un regard." text={`Du ${day(summary.start)} au ${day(summary.end)} · ${zone?.name ?? 'Toutes les zones'}`}>
        <div className="seg" role="group" aria-label="Période">
          {periods.map((p) => <Link key={p} href={`/dashboard?jours=${p}`} aria-current={p === days ? 'true' : undefined}>{p} jours</Link>)}
        </div>
      </Title>

      {summary.awaiting_ticket > 0 && (
        <Link href="/dashboard/tickets" className="warn"><Ic as={TriangleAlert} size={18} />
          <span><b>{summary.awaiting_ticket} client{summary.awaiting_ticket > 1 ? 's ont' : ' a'} payé et attend{summary.awaiting_ticket > 1 ? 'ent' : ''} un ticket.</b> Ajoutez du stock : la livraison se fera toute seule.</span>
        </Link>
      )}

      <section className="kp">
        <div className="kc">
          <div className="l">Ventes encaissées<Ic as={ChartNoAxesCombined} size={16} /></div>
          <div className="a"><b>{number(totals.gross)}</b><small>{unit}</small></div>
          <p className="c">{variation ? `${variation} par rapport aux ${days} jours précédents` : 'Pas de vente sur la période précédente'}</p>
        </div>
        <div className="kc">
          <div className="l">Votre part · {percent(100 - commission)}<Ic as={Coins} size={16} /></div>
          <div className="a"><b className="gr">{number(totals.owner_share)}</b><small>{unit}</small></div>
          <p className="c">{money(totals.platform_share, currency)} de commission</p>
        </div>
        <div className="kc">
          <div className="l">Tickets vendus<Ic as={TicketCheck} size={16} /></div>
          <div className="a"><b>{number(totals.count)}</b></div>
          <p className="c">{number(previous.count)} sur la période précédente</p>
        </div>
        <div className="kc">
          <div className="l">Tickets en vente<Ic as={Tickets} size={16} /></div>
          <div className="a"><b>{number(onSale)}</b></div>
          <p className="c">{low ? `${low} tarif${low > 1 ? 's' : ''} bientôt à court` : 'Stock suffisant'}</p>
        </div>
      </section>

      <section className="r2">
        <div className="cd ch">
          <div className="hd"><div className="t"><h2>Évolution des ventes</h2><span>Encaissements par jour, en {unit}</span></div></div>
          <div className="gq">
            <div className="sc"><span>{number(top)}</span><span>{number(top / 2)}</span><span>0</span></div>
            <div className={`sr${series.length > 7 ? ' many' : ''}`}>
              <div className="gl" style={{ top: 0 }} /><div className="gl" style={{ top: 65 }} /><div className="gl" style={{ top: 130 }} />
              {series.map((d, i) => {
                const label = `${day(d.date)} : ${money(d.gross, currency)}, ${d.count} vente${d.count > 1 ? 's' : ''}`;
                return (
                  <div className="jr" key={d.date} tabIndex={0} aria-label={label}>
                    <div className="cl"><span className="hv">{label}</span><i style={{ height: d.gross ? Math.max(2, (d.gross / top) * 131) : 0 }} /></div>
                    <span aria-hidden="true">{(series.length - 1 - i) % every === 0 ? day(d.date, series.length > 7 ? { day: 'numeric', month: 'numeric' } : { weekday: 'short', day: 'numeric' }) : ''}</span>
                  </div>
                );
              })}
            </div>
          </div>
          {summary.by_network.length > 0 && (
            <div className="pm">Par réseau
              {summary.by_network.map((row) => (
                <div key={row.network}><i style={{ background: NETWORK_COLORS[row.network] ?? 'var(--bd)' }} />{networkName(row.network)} <span>{percent(Math.round((row.gross / totals.gross) * 100))}</span></div>
              ))}
            </div>
          )}
        </div>
        <WithdrawCard balance={balance} requestKey={requestKey} />
      </section>

      <section className="r2">
        <div className="cd st">
          <div className="hd"><h2>Tarifs et stock</h2><Link className="btn s" href="/dashboard/tarifs">Gérer les tarifs</Link></div>
          {lines.length ? (
            <div className="sv"><table className="tx">
              <thead><tr><th>Tarif</th>{!zone && <th>Zone</th>}<th className="r">Prix client</th><th className="r">Vendus</th><th className="r">En vente</th></tr></thead>
              <tbody>{lines.map((l) => (
                <tr key={`${l.zone.public_id}-${l.duration}`}>
                  <td>{l.plan?.name ?? `${duration(l.duration)} (sans tarif)`}</td>
                  {!zone && <td className="mu">{l.zone.name}</td>}
                  <td className="r">{l.plan ? money(l.plan.price, currency) : '–'}</td>
                  <td className="r">{number(l.sold)}</td>
                  <td className="r">{!l.plan ? <span className="sx w">{number(l.available)} sans tarif</span> : !l.plan.is_active ? <span className="sx n">Hors vente</span> : l.on_sale < LOW_STOCK ? <span className="sx w">{l.on_sale ? `${l.on_sale}, stock bas` : 'Épuisé'}</span> : number(l.on_sale)}</td>
                </tr>
              ))}</tbody>
            </table></div>
          ) : <p className="empty">Aucun tarif pour le moment. <Link href="/dashboard/tarifs">Ajouter un tarif</Link></p>}
        </div>
        <div className="cd rw">
          <div className="hd"><h2>Derniers retraits</h2><Link className="btn s" href="/dashboard/retraits">Tout voir</Link></div>
          {payouts.length ? <div><PayoutRows payouts={payouts} /></div> : <p className="empty">Aucun retrait pour le moment.</p>}
        </div>
      </section>

      <section className="cd vt">
        <div className="hd"><h2>Ventes récentes</h2><Link className="btn s" href="/dashboard/ventes">Toutes les ventes</Link></div>
        {sales.length ? <SalesRows sales={sales} /> : (
          <p className="empty">Aucune vente pour le moment. <Link href="/dashboard/zones">Installer le bouton d’achat sur votre portail WiFi</Link></p>
        )}
      </section>
    </main>
  );
}
