import Link from 'next/link';
import { PortalLayout } from '@/components/portal-layout';

export default function NotFound() {
  return (
    <PortalLayout>
      <div className="form-kicker">Erreur 404</div>
      <h1>Page introuvable</h1>
      <p className="form-intro">L’adresse demandée n’existe pas ou a été déplacée.</p>
      <Link href="/register" className="primary-button" style={{ textDecoration: 'none' }}>Retour à l’accueil</Link>
    </PortalLayout>
  );
}
