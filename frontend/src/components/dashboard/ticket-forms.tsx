'use client';

import { useActionState } from 'react';
import { addTicketAction, deleteTicketAction, importTicketsAction, type ImportState } from '@/app/dashboard/actions';
import { duration } from '@/lib/format';
import { ActionButton, ActionForm, Status, Submit } from './ui';

export function ImportTickets({ zone }: { zone: string }) {
  const [state, action] = useActionState<ImportState, FormData>(importTicketsAction, {});
  return (
    <form action={action} className="fm">
      <input type="hidden" name="zone" value={zone} />
      <label>Fichier exporté de Mikhmon (.csv)<input type="file" name="file" accept=".csv,text/csv" required /></label>
      <Status state={state} />
      {state.lines && <ul className="lines">{state.lines.slice(0, 20).map((l, i) => <li key={i}>Ligne {l.line} : {l.message}</li>)}</ul>}
      <Submit>Importer</Submit>
      <p className="mu sm2">Un ticket déjà présent est ignoré. Si une ligne est fausse, rien n’est importé.</p>
    </form>
  );
}

export function AddTicket({ zone, durations }: { zone: string; durations: number[] }) {
  if (!durations.length) return null;
  return (
    <details><summary>Ajouter un seul ticket à la main</summary>
      <ActionForm action={addTicketAction} hidden={{ zone }} submit="Ajouter le ticket">{(v) => (
        <>
          <label>Code<input name="code" required maxLength={100} autoComplete="off" defaultValue={v.code} /></label>
          <label>Identifiant, s’il est différent du code<input name="username" maxLength={100} autoComplete="off" defaultValue={v.username} /></label>
          <label>Durée<select name="duration" defaultValue={v.duration}>{durations.map((d) => <option key={d} value={d}>{duration(d)}</option>)}</select></label>
        </>
      )}</ActionForm>
    </details>
  );
}

export function DeleteTicket({ zone, ticket, code }: { zone: string; ticket: number; code: string }) {
  return <ActionButton action={deleteTicketAction} hidden={{ zone, ticket }} className="btn s dg" confirm={`Supprimer le ticket ${code} ?`}>Supprimer</ActionButton>;
}
