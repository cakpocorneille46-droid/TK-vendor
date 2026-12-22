import type { Metadata } from 'next';
import { readNotificationsAction } from '../actions';
import { Pager } from '@/components/dashboard/pager';
import { Title } from '@/components/dashboard/title';
import { load, pageNumber, type SearchParams } from '@/lib/dashboard';
import { dateTime } from '@/lib/format';
import type { Notification, Page } from '@/lib/types';

export const metadata: Metadata = { title: 'Notifications' };

export default async function NotificationsPage({ searchParams }: { searchParams: SearchParams }) {
  const page = pageNumber((await searchParams).page);
  const data = await load<Page<Notification>>(`/v1/sales/notifications/?page=${page}`);
  return (
    <main className="pg">
      <Title title="Notifications" text="Stock épuisé, clients en attente et retraits.">
        {data.results.some((n) => !n.is_read) && <form action={readNotificationsAction}><button className="btn">Tout marquer comme lu</button></form>}
      </Title>
      <section className="cd">
        {data.results.length ? data.results.map((n) => (
          <div className={`ntf${n.is_read ? '' : ' new'}`} key={n.id}><p>{n.message}</p><span className="mu">{dateTime(n.created_at)}</span></div>
        )) : <p className="empty">Rien à signaler.</p>}
        <Pager path="/dashboard/notifications" page={page} size={25} count={data.count} params={{}} />
      </section>
    </main>
  );
}
