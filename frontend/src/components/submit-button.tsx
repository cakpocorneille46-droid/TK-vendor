'use client';

import type { ReactNode } from 'react';
import { useFormStatus } from 'react-dom';

export function SubmitButton({ children }: { children: ReactNode }) {
  const { pending } = useFormStatus();
  return (
    <button className="primary-button" type="submit" disabled={pending} data-testid="button-submit">
      {pending && <span className="spinner" aria-hidden="true" />}
      {pending ? 'Veuillez patienter…' : children}
    </button>
  );
}
