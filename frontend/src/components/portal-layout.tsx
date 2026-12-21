import type { ReactNode } from 'react';
import Link from 'next/link';
import { RadioTower } from 'lucide-react';

export function Brand({ mobile = false }: { mobile?: boolean }) {
  return (
    <Link href="/register" className={`brand ${mobile ? 'mobile-brand' : ''}`} data-testid="link-brand">
      <span className="brand-mark"><RadioTower size={19} strokeWidth={2.2} /></span>
      <span>Ticket<span style={{ color: '#dcb65f' }}>+</span></span>
    </Link>
  );
}

export function PortalLayout({
  children,
  message = 'Votre activité WiFi, bien connectée.',
}: {
  children: ReactNode;
  message?: string;
}) {
  return (
    <div className="portal-shell">
      <aside className="portal-aside" aria-label="Présentation du portail">
        <Brand />
        <div className="aside-copy">
          <span className="eyebrow">Portail exploitant WiFi</span>
          <h2>Le réseau commence par vous.</h2>
          <p>Un espace simple et fiable pour créer votre compte opérateur et préparer votre activité de hotspot.</p>
        </div>
        <div className="aside-bottom">
          <span>Un service pensé au Bénin</span>
          <div className="signal-art" aria-hidden="true"><i /><i /><i /><span /></div>
        </div>
      </aside>
      <main className="portal-main">
        <Brand mobile />
        <div className="form-wrap">{children}</div>
        <div className="dashboard-mark">{message}</div>
      </main>
    </div>
  );
}

export function FormError({ children }: { children: ReactNode }) {
  return <div className="alert alert-error" role="alert" data-testid="status-form-error">{children}</div>;
}

export function FormSuccess({ children }: { children: ReactNode }) {
  return <div className="alert alert-success" role="status" data-testid="status-form-success">{children}</div>;
}
