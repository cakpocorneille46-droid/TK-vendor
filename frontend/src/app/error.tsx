'use client';

import { FormError, PortalLayout } from '@/components/portal-layout';

export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <PortalLayout>
      <div className="form-kicker">Oups</div>
      <h1>Une erreur est survenue</h1>
      <p className="form-intro">Cette page n’a pas pu s’afficher correctement.</p>
      <FormError>{error.digest ? `Référence : ${error.digest}` : 'Erreur inattendue.'}</FormError>
      <button className="primary-button" type="button" onClick={reset} data-testid="button-retry">Réessayer</button>
    </PortalLayout>
  );
}
