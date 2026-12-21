'use client';

import { useMemo, useState } from 'react';
import { ArrowUpRight, CheckCheck, ChevronRight, LockKeyhole, Search } from 'lucide-react';
import { Ic } from './ic';
import { COULEURS_OPERATEUR, VENTES, fm } from './data';

// Carte « Ventes récentes » avec recherche par référence.
export function SalesTable() {
  const [q, setQ] = useState('');
  const rows = useMemo(() => {
    const f = q.trim().toLowerCase();
    return VENTES.filter((v) => `VTE-261013-${v.ref}`.toLowerCase().includes(f));
  }, [q]);

  return (
    <section className="cd vt" style={{ gap: 14 }}>
      <div className="hd" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div className="ho">
          <h2>Ventes récentes</h2>
          <span className="chip">1 400 confirmées</span>
        </div>
        <div className="tools">
          <label className="srch">
            <Ic as={Search} size={14} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher une référence" />
          </label>
          <button type="button" className="btn s">
            <Ic as={ArrowUpRight} size={16} />
            Toutes les ventes
          </button>
        </div>
      </div>
      <div className="sv">
        <div className="tb">
          <div className="vr h">
            <span>RÉFÉRENCE</span>
            <span>DATE ET HEURE</span>
            <span>FORFAIT</span>
            <span>PAIEMENT</span>
            <span>MONTANT CLIENT</span>
            <span>VOTRE PART · 90 %</span>
            <span>LIVRAISON</span>
            <span style={{ width: 14, flex: 'none' }} />
          </div>
          {rows.map((v) => (
            <div className="vr" key={v.ref}>
              <span>VTE-261013-{v.ref}</span>
              <span>13 oct. 2026 · {v.heure}</span>
              <span>{v.forfait}</span>
              <span className="po">
                <i style={{ background: COULEURS_OPERATEUR[v.operateur] }} />
                {v.operateur} Mobile Money
              </span>
              <span>{fm(v.client)} FCFA</span>
              <span>{fm(v.part)} FCFA</span>
              <span className="lv">
                <Ic as={CheckCheck} size={13} />
                Ticket livré
              </span>
              <span style={{ width: 14, flex: 'none' }}>
                <Ic as={ChevronRight} size={14} />
              </span>
            </div>
          ))}
        </div>
      </div>
      <div className="fl">
        <span>
          <Ic as={LockKeyhole} size={12} />
          Les codes des tickets restent masqués. Commission de 10 %, frais de collecte inclus.
        </span>
        <span>Situation au 13 oct. 2026, 18:45 · WAT</span>
      </div>
    </section>
  );
}
