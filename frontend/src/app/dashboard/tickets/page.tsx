import type { Metadata } from 'next';
import { Pager } from '@/components/dashboard/pager';
import { AddTicket, DeleteTicket, ImportTickets } from '@/components/dashboard/ticket-forms';
import { Title } from '@/components/dashboard/title';
import { load, one, pageNumber, query, requireZone, type SearchParams } from '@/lib/dashboard';
import { dateTime, duration, number } from '@/lib/format';
import type { Page, Plan, Ticket } from '@/lib/types';

export const metadata: Metadata = { title: 'Tickets' };
const STATUS = { available: 'Disponible', reserved: 'Réservé', sold: 'Vendu' };
const TONE = { available: '', reserved: ' w', sold: ' n' };

export default async function TicketsPage({ searchParams }: { searchParams: SearchParams }) {
  const raw = await searchParams;
  const page = pageNumber(raw.page);
  const filters = { search: one(raw.search).slice(0, 50), status: one(raw.status) in STATUS ? one(raw.status) : '' };
  const zone = await requireZone();
  const [tickets, plans] = await Promise.all([
    load<Page<Ticket>>(`/v1/catalog/zones/${zone.public_id}/tickets/${query({ ...filters, page, page_size: 25 })}`),
    load<Plan[]>(`/v1/catalog/zones/${zone.public_id}/plans/`),
  ]);
  return (
    <main className="pg">
      <Title title="Tickets" text={`${zone.name} · ${number(zone.sellable_tickets)} disponibles`} />
      <section className="r2">
        <div className="cd">
          <form className="flt">
            <label>Code ou identifiant<input name="search" defaultValue={filters.search} /></label>
            <label>État<select name="status" defaultValue={filters.status}><option value="">Tous</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <button className="btn">Filtrer</button>
          </form>
          {tickets.results.length ? (
            <div className="sv"><table className="tx"><thead><tr><th>Code</th><th>Identifiant</th><th>Durée</th><th>État</th><th /></tr></thead>
              <tbody>{tickets.results.map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.code}</td><td className="mono">{t.username}</td><td>{duration(t.duration)}</td>
                  <td><span className={`sx${TONE[t.status]}`}>{STATUS[t.status]}</span>{t.delivered_at && <span className="mu"> {dateTime(t.delivered_at)}</span>}</td>
                  <td className="r">{t.status === 'available' && <DeleteTicket zone={zone.public_id} ticket={t.id} code={t.code} />}</td>
                </tr>
              ))}</tbody></table></div>
          ) : <p className="empty">Aucun ticket{filters.search || filters.status ? ' ne correspond' : '. Importez votre premier fichier'}.</p>}
          <Pager path="/dashboard/tickets" page={page} size={25} count={tickets.count} params={filters} />
        </div>
        <div className="cd"><h2>Ajouter du stock</h2><ImportTickets zone={zone.public_id} /><AddTicket zone={zone.public_id} durations={plans.map((p) => p.duration)} /></div>
      </section>
    </main>
  );
}
