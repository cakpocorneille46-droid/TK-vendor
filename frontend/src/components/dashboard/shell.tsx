'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import Link from 'next/link';
import {
  Bell,
  ChartNoAxesCombined,
  ChevronDown,
  ImagePlus,
  LayoutDashboard,
  LogOut,
  Menu,
  MessagesSquare,
  Plus,
  Settings2,
  SlidersHorizontal,
  SquareArrowOutUpRight,
  Tickets,
  Users,
  Wallet,
  Wifi,
} from 'lucide-react';
import { logoutAction } from '@/app/actions';
import { Ic } from './ic';

export type DashboardUser = { name: string; short: string; initials: string; photoUrl: string | null };

// Coque du dashboard : menu latéral, voile mobile, en-tête (zone WiFi + profil).
export function DashboardShell({ user, children }: { user: DashboardUser; children: ReactNode }) {
  const [navOpen, setNavOpen] = useState(false);
  const [zoneOpen, setZoneOpen] = useState(false);
  const [profOpen, setProfOpen] = useState(false);
  const zoneRef = useRef<HTMLButtonElement>(null);
  const profRef = useRef<HTMLDivElement>(null);

  // Ferme les menus déroulants quand on clique ailleurs ou qu'on appuie sur Échap.
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (zoneRef.current && !zoneRef.current.contains(t)) setZoneOpen(false);
      if (profRef.current && !profRef.current.contains(t)) setProfOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setZoneOpen(false);
        setProfOpen(false);
        setNavOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  const closeNav = () => setNavOpen(false);
  const navClick = (e: React.MouseEvent) => {
    e.preventDefault(); // liens factices tant que les pages n'existent pas
    closeNav();
  };

  return (
    <div className="dash">
      <div className="app">
        <aside className={`nav${navOpen ? ' on' : ''}`} id="nav">
          <div className="idn">
            <span className="emb">
              <Ic as={Wifi} size={23.76} />
            </span>
            <b>kɔna</b>
          </div>

          <div className="grp">
            <p className="lbl">{'  ESPACE EXPLOITANT'}</p>
            <a className="ni on" href="#" onClick={navClick}>
              <Ic as={LayoutDashboard} size={19.44} nav />
              <span className="t">Vue d’ensemble</span>
            </a>
            <a className="ni" href="#" onClick={navClick}>
              <Ic as={ChartNoAxesCombined} size={19.44} nav />
              <span className="t">Ventes</span>
            </a>
            <a className="ni" href="#" onClick={navClick}>
              <Ic as={Tickets} size={19.44} nav />
              <span className="t">Tickets</span>
              <em>730</em>
            </a>
            <a className="ni" href="#" onClick={navClick}>
              <Ic as={SlidersHorizontal} size={19.44} nav />
              <span className="t">Tarifs</span>
            </a>
            <a className="ni" href="#" onClick={navClick}>
              <Ic as={Wallet} size={19.44} nav />
              <span className="t">Retraits</span>
            </a>
          </div>

          <div className="grp">
            <p className="lbl">{'  VOTRE RÉSEAU'}</p>
            <a className="ni s" href="#" onClick={navClick}>
              <Ic as={Users} size={19.44} nav />
              <span className="nw">Mes clients</span>
            </a>
            <a className="ni s" href="#" onClick={navClick}>
              <Ic as={ChartNoAxesCombined} size={19.44} nav />
              <span className="nw">Mon activités wifi</span>
            </a>
            <a className="ni s" href="#" onClick={navClick}>
              <Ic as={Settings2} size={19.44} nav />
              <span className="nw">Paramètres</span>
            </a>
          </div>

          <div className="sp" />

          <div className="help">
            <Ic as={MessagesSquare} size={21.6} nav />
            <b>Un coup de main ?</b>
            <p>Notre équipe vous accompagne au quotidien.</p>
            <a href="#" onClick={navClick}>
              Contacter le support ↗
            </a>
          </div>

          <div className="ter">
            <span className="flag">
              <i />
              <div>
                <i style={{ background: '#edc65c' }} />
                <i style={{ background: '#c87965' }} />
              </div>
            </span>
            Bénin · FCFA
          </div>
        </aside>

        <div className={`scr${navOpen ? ' on' : ''}`} id="scr" onClick={closeNav} />

        <div className="content">
          <header>
            <button type="button" className="bur" aria-label="Ouvrir le menu" onClick={() => setNavOpen(true)}>
              <Ic as={Menu} size={18} />
            </button>

            <button
              type="button"
              className="net"
              ref={zoneRef}
              aria-expanded={zoneOpen}
              onClick={() => setZoneOpen((o) => !o)}
            >
              <span className="nid">AW</span>
              <span className="nm">
                <span className="sb" style={{ color: 'var(--tx)', fontSize: 13 }}>
                  Akpakpa Wi-Fi
                </span>
                <span>Cotonou, Bénin</span>
              </span>
              <Ic as={ChevronDown} size={14} />
              <span className={`pop${zoneOpen ? ' on' : ''}`} onClick={(e) => e.stopPropagation()}>
                <span className="zn on">
                  <span className="nw" style={{ display: 'flex', alignItems: 'center' }}>
                    <i className="d" />
                    Akpakpa Wi-Fi
                  </span>
                  <small>Cotonou</small>
                </span>
                <span className="zn">
                  <span className="nw">Calavi Wi-Fi</span>
                  <small>Calavi</small>
                </span>
                <span className="zn">
                  <span className="nw">Porto-Novo Wi-Fi</span>
                  <small>Porto-Novo</small>
                </span>
                <hr />
                <span className="zn add">
                  <Ic as={Plus} size={14} />
                  <span className="nw">+ Ajouter une Wi-Fi zone</span>
                </span>
              </span>
            </button>

            <div className="acc">
              <a className="tag" href="#" target="_blank" rel="noopener" role="button">
                <span>page de vente</span>
                <Ic as={SquareArrowOutUpRight} size={12} />
              </a>
              <span className="vs" />
              <Ic as={Bell} size={18} />
              <div className="prof" ref={profRef}>
                <button type="button" className="pb" aria-expanded={profOpen} onClick={() => setProfOpen((o) => !o)}>
                  <span className="av">
                    {user.photoUrl ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={user.photoUrl} alt="" />
                    ) : (
                      user.initials
                    )}
                  </span>
                  <span>{user.short}</span>
                  <Ic as={ChevronDown} size={14} />
                </button>
                <div className={`pop right${profOpen ? ' on' : ''}`}>
                  <Link className="zn" href="/profile/photo">
                    <span className="nw" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <Ic as={ImagePlus} size={14} />
                      {user.photoUrl ? 'Changer ma photo' : 'Ajouter une photo'}
                    </span>
                  </Link>
                  <hr />
                  <form action={logoutAction}>
                    <button type="submit" className="zn">
                      <span className="nw" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <Ic as={LogOut} size={14} />
                        Se déconnecter
                      </span>
                    </button>
                  </form>
                </div>
              </div>
            </div>
          </header>

          {children}
        </div>
      </div>
    </div>
  );
}
