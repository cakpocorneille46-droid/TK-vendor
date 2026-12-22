'use client';

import { useActionState, useEffect, useRef, useState, type ReactNode } from 'react';
import { useFormStatus } from 'react-dom';
import { Check, Copy } from 'lucide-react';
import type { FormState } from '@/lib/types';
import { Ic } from './ic';

type Action = (state: FormState, data: FormData) => Promise<FormState>;

export function Submit({ children, className = 'cta', disabled = false }: { children: ReactNode; className?: string; disabled?: boolean }) {
  const { pending } = useFormStatus();
  return <button type="submit" className={className} disabled={pending || disabled}>{pending ? 'Patientez…' : children}</button>;
}

export function Status({ state }: { state: FormState }) {
  if (state.error) return <p className="msg er" role="alert">{state.error}</p>;
  if (state.success) return <p className="msg ok" role="status">{state.success}</p>;
  return null;
}

/** Formulaire complet : après un succès il se vide (sauf `keep`), après une erreur il garde la saisie. */
export function ActionForm({ action, hidden = {}, submit, children, keep = false, onDone }: {
  action: Action; hidden?: Record<string, string | number>; submit: string; keep?: boolean;
  children: (values: Record<string, string>) => ReactNode; onDone?: () => void;
}) {
  const [state, run] = useActionState(action, {});
  const done = useRef(onDone);
  done.current = onDone;
  const count = useRef(0);
  const last = useRef(state);
  if (last.current !== state) { last.current = state; if (!(keep && state.done)) count.current += 1; }
  useEffect(() => { if (state.done) done.current?.(); }, [state]);
  return (
    <form action={run} className="fm">
      {Object.entries(hidden).map(([name, value]) => <input key={name} type="hidden" name={name} value={value} />)}
      {/* La clé recrée les champs avec les bonnes valeurs après chaque réponse. */}
      <div className="fm" key={count.current}>{children(state.values ?? {})}</div>
      <Status state={state} />
      <Submit>{submit}</Submit>
    </form>
  );
}

/** Petit bouton d'action, avec une question avant les gestes irréversibles. */
export function ActionButton({ action, hidden, children, confirm, className = 'btn s' }: {
  action: Action; hidden: Record<string, string | number>; children: ReactNode; confirm?: string; className?: string;
}) {
  const [state, run] = useActionState(action, {});
  return (
    <form action={run} className="ab" onSubmit={(e) => { if (confirm && !window.confirm(confirm)) e.preventDefault(); }}>
      {Object.entries(hidden).map(([name, value]) => <input key={name} type="hidden" name={name} value={value} />)}
      <Submit className={className}>{children}</Submit>
      {state.error && <p className="msg er" role="alert">{state.error}</p>}
    </form>
  );
}

export function CopyButton({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button type="button" className="btn s" onClick={async () => {
      try {
        await navigator.clipboard.writeText(value);
      } catch {
        window.prompt('Copiez ce texte :', value); // navigateur sans accès au presse-papiers
        return;
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }}>
      <Ic as={copied ? Check : Copy} size={14} />{copied ? 'Copié' : label}
    </button>
  );
}
