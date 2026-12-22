'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Bell, ChartNoAxesCombined, ChevronDown, ImagePlus, LayoutDashboard, LogOut, Menu, MessagesSquare,
  Plus, Settings2, SlidersHorizontal, SquareArrowOutUpRight, Tickets, Wallet, Wifi, type LucideIcon,
} from 'lucide-react';
import { logoutAction } from '@/app/actions';
import { selectZoneAction } from '@/app/dashboard/actions';
import { number } from '@/lib/format';
import type { Zone } from '@/lib/types';
import { Ic } from './ic';

export type DashboardUser = { short: string; initials: string; photoUrl: string | null };
type Props = { user: DashboardUser; zones: Zone[]; zone: Zone | null; unread: number; support: string; children: ReactNode };

// Coque du dashboard : menu latéral, voile mobile, en-tête (zone WiFi + profil).
export function DashboardShell({ user, zones, zone, unread, support, children }: Props) {
  const [navOpen, setNavOpen] = useState(false);
  const [menu, setMenu] = useState<'zone' | 'profile' | null>(null);
  const path = usePathname();

  // Ferme les menus quand on change de page, qu'on clique ailleurs ou qu'on appuie sur Échap.
  useEffect(() => { setNavOpen(false); setMenu(null); }, [path]);
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (!(e.target as Element).closest?.('[data-menu]')) setMenu(null);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setMenu(null); setNavOpen(false); } };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, []);

  const toggle = (name: 'zone' | 'profile') => setMenu((m) => (m === name ? null : name));
  const stock = (zone ? [zone] : zones).reduce((sum, z) => sum + z.sellable_tickets, 0);
  const item = (href: string, label: string, icon: LucideIcon, extra?: ReactNode) => {
    const on = path === href;
    return (
      <Link className={`ni${on ? ' on' : ''}`} href={href} aria-current={on ? 'page' : undefined}>
        <Ic as={icon} size={19.44} nav /><span className="t">{label}</span>{extra}
      </Link>
    );
  };

  return (
    <div className="dash">
      <div className="app">
        <aside className={`nav${navOpen ? ' on' : ''}`} id="nav">
          <div className="idn"><span className="emb"><Ic as={Wifi} size={23.76} /></span><b>Ticket+</b></div>
          <nav className="grp" aria-label="Menu principal">
            <p className="lbl">ESPACE EXPLOITANT</p>
            {item('/dashboard', 'Vue d’ensemble', LayoutDashboard)}
            {item('/dashboard/ventes', 'Ventes', ChartNoAxesCombined)}
            {item('/dashboard/tickets', 'Tickets', Tickets, <em>{number(stock)}</em>)}
            {item('/dashboard/tarifs', 'Tarifs', SlidersHorizontal)}
            {item('/dashboard/retraits', 'Retraits', Wallet)}
            <p className="lbl" style={{ marginTop: 18 }}>VOTRE RÉSEAU</p>
            {item('/dashboard/zones', 'WiFi zones', Wifi)}
            {item('/dashboard/parametres', 'Paramètres', Settings2)}
          </nav>
          <div className="sp" />
          {support && (
            <div className="help">
              <Ic as={MessagesSquare} size={21.6} nav />
              <b>Un coup de main ?</b>
              <a href={support.includes('@') ? `mailto:${support}` : `tel:${support.replace(/\s/g, '')}`}>{support}</a>
            </div>
          )}
        </aside>
        <div className={`scr${navOpen ? ' on' : ''}`} onClick={() => setNavOpen(false)} />

        <div className="content">
          <header>
            <button type="button" className="bur" aria-label="Ouvrir le menu" aria-expanded={navOpen} aria-controls="nav" onClick={() => setNavOpen(true)}><Ic as={Menu} size={18} /></button>

            {zones.length > 0 && (
              <div className="prof" data-menu>
                <button type="button" className="net" aria-expanded={menu === 'zone'} onClick={() => toggle('zone')}>
                  <span className="nid"><Ic as={Wifi} size={16} /></span>
                  <span className="nm">
                    <span className="sb" style={{ color: 'var(--tx)', fontSize: 13 }}>{zone?.name ?? 'Toutes les zones'}</span>
                    <span>{zone ? `${zone.area}, ${zone.city}` : `${zones.length} WiFi zone${zones.length > 1 ? 's' : ''}`}</span>
                  </span>
                  <Ic as={ChevronDown} size={14} />
                </button>
                <div className={`pop${menu === 'zone' ? ' on' : ''}`}>
                  <form action={selectZoneAction} onSubmit={() => setMenu(null)}>
                    <button className={`zn${zone ? '' : ' on'}`} name="zone" value="">Toutes les zones</button>
                    {zones.map((z) => (
                      <button key={z.public_id} className={`zn${zone?.public_id === z.public_id ? ' on' : ''}`} name="zone" value={z.public_id}>
                        <span className="nw el">{z.name}</span><small>{z.city}</small>
                      </button>
                    ))}
                  </form>
                  <hr />
                  <Link className="zn add" href="/dashboard/zones#nouvelle"><Ic as={Plus} size={14} />Ajouter une WiFi zone</Link>
                </div>
              </div>
            )}

            <div className="acc">
              {zone && <a className="tag" href={zone.purchase_url} target="_blank" rel="noopener noreferrer">page de vente<Ic as={SquareArrowOutUpRight} size={12} /></a>}
              <Link href="/dashboard/notifications" className="bell" aria-label={unread ? `Notifications : ${unread} non lue${unread > 1 ? 's' : ''}` : 'Notifications'}>
                <Ic as={Bell} size={18} />{unread > 0 && <em>{unread > 9 ? '9+' : unread}</em>}
              </Link>
              <div className="prof" data-menu>
                <button type="button" className="pb" aria-expanded={menu === 'profile'} aria-label="Mon compte" onClick={() => toggle('profile')}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <span className="av">{user.photoUrl ? <img src={user.photoUrl} alt="" /> : user.initials}</span>
                  <span>{user.short}</span><Ic as={ChevronDown} size={14} />
                </button>
                <div className={`pop right${menu === 'profile' ? ' on' : ''}`}>
                  <Link className="zn ic" href="/profile/photo"><Ic as={ImagePlus} size={14} />{user.photoUrl ? 'Changer ma photo' : 'Ajouter une photo'}</Link>
                  <Link className="zn ic" href="/dashboard/parametres"><Ic as={Settings2} size={14} />Paramètres</Link>
                  <hr />
                  <form action={logoutAction}><button type="submit" className="zn ic"><Ic as={LogOut} size={14} />Se déconnecter</button></form>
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
