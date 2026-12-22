import { NETWORK_COLORS, dateTime, money, networkName } from '@/lib/format';
import type { Sale } from '@/lib/types';

export function SalesRows({ sales }: { sales: Sale[] }) {
  return (
    <div className="sv">
      <table className="tx">
        <thead><tr><th>Référence</th><th>Date</th><th>Zone</th><th>Tarif</th><th>Paiement</th><th className="r">Prix client</th><th className="r">Votre part</th></tr></thead>
        <tbody>
          {sales.map((sale) => (
            <tr key={sale.order_ref}>
              <td className="mono">{sale.order_ref}</td>
              <td className="mu">{dateTime(sale.created_at)}</td>
              <td>{sale.zone_name}</td>
              <td>{sale.plan_name}</td>
              <td><span className="po"><i style={{ background: NETWORK_COLORS[sale.network] ?? 'var(--bd)' }} />{networkName(sale.network)}</span></td>
              <td className="r">{money(sale.price, sale.currency)}</td>
              <td className="r gr">{money(sale.owner_share, sale.currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
