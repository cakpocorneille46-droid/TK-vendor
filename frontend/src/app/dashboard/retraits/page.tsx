import type { Metadata } from 'next';
import { randomUUID } from 'node:crypto';
import { DestinationForm } from '@/components/dashboard/destination-form';
import { Pager } from '@/components/dashboard/pager';
import { PayoutRows } from '@/components/dashboard/payout-rows';
import { Title } from '@/components/dashboard/title';
import { WithdrawCard } from '@/components/dashboard/withdraw-card';
import { load, loadBalance, pageNumber, type SearchParams } from '@/lib/dashboard';
import { money, networkName } from '@/lib/format';
import type { Page, Payout } from '@/lib/types';

export const metadata: Metadata = { title: 'Retraits' };

export default async function PayoutsPage({ searchParams }: { searchParams: SearchParams }) {
  const page = pageNumber((await searchParams).page);
  const [balance, payouts] = await Promise.all([loadBalance(), load<Page<Payout>>(`/v1/payouts/?page=${page}`)]);
  const { destination } = balance;
  return (
    <main className="pg">
      <Title title="Retraits" text={`${money(balance.paid, balance.currency)} versés depuis le début`} />
      <section className="r2">
        <div className="cd">
          <h2>Historique</h2>
          {payouts.results.length ? <div><PayoutRows payouts={payouts.results} /></div> : <p className="empty">Aucun retrait pour le moment.</p>}
          <Pager path="/dashboard/retraits" page={page} size={25} count={payouts.count} params={{}} />
        </div>
        <div className="col">
          <WithdrawCard balance={balance} requestKey={randomUUID()} />
          <div className="cd" id="compte">
            <h2>Compte de retrait</h2>
            <p className="mu">{destination ? `Actuel : ${networkName(destination.network)} ${destination.phone}` : 'Le numéro qui recevra votre argent.'}</p>
            <DestinationForm balance={balance} />
          </div>
        </div>
      </section>
    </main>
  );
}
