import { ArrowUpRight } from 'lucide-react';
import { dateTime, money, networkName } from '@/lib/format';
import type { Payout } from '@/lib/types';
import { Ic } from './ic';

const TONE: Record<Payout['status'], string> = { requested: ' w', processing: ' w', paid: '', failed: ' x' };

export function PayoutRows({ payouts }: { payouts: Payout[] }) {
  return payouts.map((p) => (
    <div className="wr" key={p.public_ref}>
      <span className="wi"><Ic as={ArrowUpRight} size={15} /></span>
      <div>
        <b>{money(p.amount, p.currency)}</b>
        <span>{dateTime(p.created_at)} · {networkName(p.network)} {p.phone}</span>
        {p.status === 'failed' && <span>La somme est revenue dans votre solde.</span>}
      </div>
      <span className={`sx${TONE[p.status]}`}>{p.status_label}</span>
    </div>
  ));
}
