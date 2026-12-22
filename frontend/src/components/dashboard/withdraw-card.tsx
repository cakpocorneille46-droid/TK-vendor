'use client';

import { useActionState, useState } from 'react';
import Link from 'next/link';
import { Wallet } from 'lucide-react';
import { requestPayoutAction } from '@/app/dashboard/actions';
import { currencyLabel, money, networkName, number } from '@/lib/format';
import type { Balance } from '@/lib/types';
import { Status, Submit } from './ui';

// `requestKey` identifie cette demande : la renvoyer (double appui, réseau coupé) ne crée pas un second retrait.
export function WithdrawCard({ balance, requestKey }: { balance: Balance; requestKey: string }) {
  const [state, action] = useActionState(requestPayoutAction, {});
  const [amount, setAmount] = useState('');
  const { available, minimum, currency, destination, pending } = balance;
  const n = Number(amount.replace(/\D/g, '')) || 0;
  const note = pending
    ? 'Un retrait est déjà en cours.'
    : available < minimum
      ? `Retrait possible à partir de ${money(minimum, currency)}.`
      : n > available
        ? 'Ce montant dépasse votre solde disponible.'
        : n && n < minimum
          ? `Le minimum est de ${money(minimum, currency)}.`
          : '';

  return (
    <div className="cd so">
      <div className="hd"><span className="sb">Votre solde disponible</span><Wallet size={19} strokeWidth={24 / 19} aria-hidden="true" /></div>
      <div className="dp">
        <div className="n"><b>{number(available)}</b><small>{currencyLabel(currency)}</small></div>
        {pending > 0 && <p>{money(pending, currency)} en cours de retrait, déjà déduits.</p>}
      </div>
      <hr />
      {destination ? (
        <form action={action} className="fm">
          <input type="hidden" name="key" value={requestKey} />
          <div className="mt">
            <div>
              <label htmlFor="amt">Montant à retirer</label>
              <div className="z">
                <input id="amt" name="amount" value={amount} inputMode="numeric" placeholder="0" autoComplete="off" onChange={(e) => setAmount(e.target.value)} />
                <small>{currencyLabel(currency)}</small>
              </div>
            </div>
            <button type="button" onClick={() => setAmount(String(available))}>Tout retirer</button>
          </div>
          <div className="dst">
            <span className="mtn">{networkName(destination.network)}</span>
            <div><b>{destination.phone}</b></div>
            <Link href="/dashboard/retraits#compte">Modifier</Link>
          </div>
          <Status state={state} />
          <Submit disabled={!n || !!note}>Demander un retrait</Submit>
          {note && <p className="nt">{note}</p>}
        </form>
      ) : (
        <>
          <p className="nt l">Indiquez le numéro Mobile Money qui recevra votre argent.</p>
          <Link className="cta" href="/dashboard/retraits#compte">Ajouter mon numéro</Link>
        </>
      )}
    </div>
  );
}
