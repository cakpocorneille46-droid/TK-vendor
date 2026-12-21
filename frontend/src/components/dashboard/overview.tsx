import {
  ArrowUpRight,
  CalendarDays,
  ChartNoAxesCombined,
  CheckCheck,
  ChevronDown,
  Clock3,
  Coins,
  Download,
  Pencil,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  TicketCheck,
  Tickets,
  Upload,
} from 'lucide-react';
import { Ic } from './ic';
import { RETRAITS, SERIE, TARIFS, fm } from './data';
import { SalesTable } from './sales-table';
import { WithdrawCard } from './withdraw-card';

// Contenu de la page « Vue d'ensemble » (données de démonstration pour l'instant).
export function Overview({ holder }: { holder: string }) {
  const last = SERIE.length - 1;
  return (
    <main className="pg">
      <div className="ttl">
        <div>
          <h1>Votre activité, en un regard.</h1>
          <p>Les ventes avancent. Gardez la main sur votre réseau.</p>
        </div>
        <div className="acts">
          <button type="button" className="btn">
            <Ic as={CalendarDays} size={16} />7 – 13 oct. 2026
          </button>
          <button type="button" className="btn">
            <Ic as={Download} size={16} />
            Exporter
          </button>
        </div>
      </div>

      <section className="kp">
        <div className="kc">
          <div className="l">
            Ventes encaissées
            <Ic as={ChartNoAxesCombined} size={16} />
          </div>
          <div className="a">
            <b className="gr">420 000</b>
            <small>FCFA</small>
          </div>
          <p className="c gr">+20 % vs les 7 jours précédents</p>
        </div>
        <div className="kc">
          <div className="l">
            Votre part · 90 %
            <Ic as={Coins} size={16} />
          </div>
          <div className="a">
            <b className="gr">378 000</b>
            <small>FCFA</small>
          </div>
          <p className="c">42 000 FCFA de commission · 10 %</p>
        </div>
        <div className="kc">
          <div className="l">
            Tickets vendus
            <Ic as={TicketCheck} size={16} />
          </div>
          <div className="a">
            <b>1 400</b>
          </div>
          <p className="c">1 ticket unique par vente confirmée</p>
        </div>
        <div className="kc">
          <div className="l">
            Tickets disponibles
            <Ic as={Tickets} size={16} />
          </div>
          <div className="a">
            <b>730</b>
          </div>
          <p className="c">3 tarifs actifs · 1 stock à surveiller</p>
        </div>
      </section>

      <section className="r2">
        <div className="cd ch">
          <div className="hd">
            <div className="t">
              <h2>Évolution des ventes</h2>
              <span>Encaissements confirmés · 7 derniers jours</span>
            </div>
            <div className="per">
              Par jour
              <Ic as={ChevronDown} size={12} />
            </div>
          </div>
          <div className="sm">
            <span className="nw">
              <b>420 000 </b>
              <small>FCFA</small>
            </span>
            <span className="up nw">↗ 20 %</span>
            <span className="mu nw">vs 350 000 FCFA la semaine précédente</span>
          </div>
          <div className="gq">
            <div className="sc">
              <span>100 k</span>
              <span>50 k</span>
              <span>0</span>
            </div>
            <div className="sr">
              <div className="gl" style={{ top: 0 }} />
              <div className="gl" style={{ top: 65 }} />
              <div className="gl" style={{ top: 130 }} />
              {SERIE.map((d, i) => (
                <div className="jr" key={d.jour}>
                  <div className="cl">
                    {i === last && <span className="hv">88 000</span>}
                    <i className={i === last ? 'on' : ''} style={{ height: d.hauteur }} />
                  </div>
                  <span className={i === last ? 'on' : ''}>{d.jour}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="pm">
            ENCAISSEMENTS
            <div>
              <i style={{ background: '#f5ce52' }} />
              MTN <span>62 %</span>
            </div>
            <div>
              <i style={{ background: '#dde8f3' }} />
              Moov <span>28 %</span>
            </div>
            <div>
              <i style={{ background: '#eee1d9' }} />
              Celtiis <span>10 %</span>
            </div>
          </div>
        </div>

        <WithdrawCard holder={holder} />
      </section>

      <section className="r2">
        <div className="cd st">
          <div className="hd">
            <div className="fx" style={{ gap: 10 }}>
              <h2>Tickets &amp; tarifs</h2>
              <span className="mu" style={{ fontSize: 11 }}>
                3 tarifs actifs
              </span>
            </div>
            <button type="button" className="btn s">
              <Ic as={SlidersHorizontal} size={16} />
              Gérer les tarifs
            </button>
          </div>
          <div className="tb">
            <div className="tr h">
              <span>FORFAIT</span>
              <span>PRIX CLIENT</span>
              <span>VOTRE PART · 90 %</span>
              <span>VENDUS¹</span>
              <span>DISPONIBLES</span>
              <span style={{ width: 16, flex: 'none' }} />
            </div>
            {TARIFS.map((t) => (
              <div className="tr" key={t.forfait}>
                <span className="fo">
                  <span className="dur">
                    <Ic as={Clock3} size={14} />
                  </span>
                  {t.forfait}
                </span>
                <span>{t.prix} FCFA</span>
                <span className="gr">{t.part} FCFA</span>
                <span>{t.vendus}</span>
                <span className={`sk${t.stockBas ? ' lo' : ''}`}>
                  <b>{t.dispo}</b>
                  <span className="jg">
                    <i style={{ width: t.jauge }} />
                  </span>
                  {t.stockBas && <small>Stock bas</small>}
                </span>
                <span style={{ width: 16, flex: 'none' }}>
                  <Ic as={Pencil} size={16} />
                </span>
              </div>
            ))}
          </div>
          <div>
            <div className="im">
              <Ic as={Upload} size={22} />
              <div>
                <span style={{ color: 'var(--tx)', fontSize: 12 }}>Alimentez votre stock depuis un fichier</span>
                <span>Fichier du routeur · CSV ou TXT · Pas de synchronisation automatique</span>
              </div>
              <button type="button" className="btn s">
                <Ic as={Plus} size={16} />
                Importer
              </button>
            </div>
            <div className="li">
              <Ic as={CheckCheck} size={12} />
              13 oct. · tickets_13oct.csv : 600 ajoutés, 12 doublons écartés. ¹ Sur la période.
            </div>
          </div>
        </div>

        <div className="cd rw">
          <div className="hd">
            <h2>Derniers retraits</h2>
            <Ic as={ArrowUpRight} size={16} />
          </div>
          <div>
            {RETRAITS.map((w, i) => (
              <div className="wr" key={w.detail}>
                <span className="wi">
                  <Ic as={ArrowUpRight} size={15} />
                </span>
                <div>
                  <b>{w.montant} FCFA</b>
                  <span>{w.detail}</span>
                </div>
                <span className={`sx${i === 0 ? ' w' : ''}`}>{w.statut}</span>
              </div>
            ))}
          </div>
          <div className="rc">
            <span>{fm(180000)} FCFA versés sur la période</span>
            <span>0 frais</span>
          </div>
          <div className="sh">
            <Ic as={ShieldCheck} size={16} />
            <p>Votre part de 90 % est répartie à chaque vente sur votre sous-compte FedaPay Marketplace.</p>
          </div>
        </div>
      </section>

      <SalesTable />

      <div className="ft">
        <span>Données de démonstration · Interface statique · Montants en francs CFA (XOF)</span>
        <span>Conçu pour les réseaux Wi-Fi du Bénin</span>
      </div>
    </main>
  );
}
