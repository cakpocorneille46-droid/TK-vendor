'use client';

import { useState } from 'react';
import { ArrowUpRight, ChevronDown, Wallet } from 'lucide-react';
import { Ic } from './ic';
import { SOLDE, fm } from './data';

// Carte « Votre solde disponible » : montant saisi, validation contre le solde, note dynamique.
export function WithdrawCard({ holder }: { holder: string }) {
  const [amount, setAmount] = useState('50 000');
  const [sent, setSent] = useState(false);

  const n = parseInt(amount.replace(/\D/g, ''), 10) || 0;
  const tooHigh = n > SOLDE;
  const note = sent
    ? 'Demande de retrait envoyée (démonstration)'
    : tooHigh
      ? 'Montant supérieur à votre solde disponible'
      : `Retrait gratuit · Vous recevez ${fm(n)} FCFA`;

  return (
    <div className="cd so">
      <div className="hd">
        <span className="sb">Votre solde disponible</span>
        <span style={{ color: 'var(--gr)', display: 'inline-flex' }}>
          <Wallet size={19} strokeWidth={24 / 19} style={{ color: 'var(--gr)' }} aria-hidden="true" />
        </span>
      </div>
      <div className="dp">
        <div className="n">
          <b>{fm(SOLDE)}</b>
          <small>FCFA</small>
        </div>
        <p>30 000 FCFA en cours de retrait, hors solde disponible.</p>
      </div>
      <hr />
      <div className="mt">
        <div>
          <label htmlFor="amt">Montant à retirer</label>
          <div className="z">
            <input
              id="amt"
              value={amount}
              inputMode="numeric"
              onChange={(e) => {
                setAmount(e.target.value);
                setSent(false);
              }}
            />
            <small>FCFA</small>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setAmount(fm(SOLDE));
            setSent(false);
          }}
        >
          Tout retirer
        </button>
      </div>
      <div className="dst">
        <span className="mtn">MTN</span>
        <div>
          <span style={{ color: 'var(--tx)', fontSize: 11 }}>Mobile Money · {holder}</span>
          <span>+229 01 •• •• 42 18</span>
        </div>
        <Ic as={ChevronDown} size={14} />
      </div>
      <button type="button" className="cta" disabled={!(n > 0 && !tooHigh)} onClick={() => setSent(true)}>
        <Ic as={ArrowUpRight} size={16} />
        Demander un retrait
      </button>
      <p className="nt">{note}</p>
    </div>
  );
}
