'use client';

import { useActionState, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, Camera } from 'lucide-react';
import { useFormStatus } from 'react-dom';
import { uploadPhotoAction } from '@/app/actions';
import { FormError } from '@/components/portal-layout';
import type { FormState } from '@/lib/types';

const ACCEPTED = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_BYTES = 5 * 1024 * 1024;
const MAX_SIDE = 640; // côté maximal après réduction

// Réduit l'image dans le navigateur : on envoie ~60 Ko au lieu de plusieurs Mo (connexions faibles).
async function shrink(file: File): Promise<File> {
  try {
    const bitmap = await createImageBitmap(file);
    const ratio = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * ratio);
    canvas.height = Math.round(bitmap.height * ratio);
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, 'image/jpeg', 0.85));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' });
  } catch {
    return file; // si la réduction échoue, on garde l'original
  }
}

function SaveButton({ disabled }: { disabled: boolean }) {
  const { pending } = useFormStatus();
  return (
    <button className="primary-button" type="submit" disabled={disabled || pending} data-testid="button-save-photo">
      {pending && <span className="spinner" aria-hidden="true" />}
      {pending ? 'Envoi en cours…' : <>Enregistrer et continuer <ArrowRight size={17} /></>}
    </button>
  );
}

export function PhotoForm({ initials, currentUrl }: { initials: string; currentUrl: string | null }) {
  const [state, action] = useActionState<FormState, FormData>(uploadPhotoAction, {});
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [localError, setLocalError] = useState('');
  const [hasFile, setHasFile] = useState(false);

  // Libère l'adresse temporaire de l'aperçu quand elle change ou quand on quitte la page.
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  async function onPick(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = e.target.files?.[0];
    setLocalError('');
    if (!picked) return;
    if (!ACCEPTED.includes(picked.type)) {
      e.target.value = '';
      setHasFile(false);
      setLocalError('Format non accepté. Utilisez une image JPEG, PNG ou WebP.');
      return;
    }
    const ready = await shrink(picked);
    if (ready.size > MAX_BYTES) {
      e.target.value = '';
      setHasFile(false);
      setLocalError('Cette image dépasse 5 Mo. Choisissez-en une plus légère.');
      return;
    }
    if (ready !== picked && input.current) {
      const dt = new DataTransfer();
      dt.items.add(ready);
      input.current.files = dt.files;
    }
    setPreview(URL.createObjectURL(ready));
    setHasFile(true);
  }

  const shown = preview ?? currentUrl;
  const error = localError || state.error;

  return (
    <>
      <div className="steps" aria-label="Étape 4 sur 4"><span className="step done" /><span className="step done" /><span className="step done" /><span className="step active" /></div>
      {error && <FormError>{error}</FormError>}
      <form action={action}>
        <label className="photo-drop" htmlFor="profile-photo" data-testid="drop-photo">
          <span className={`photo-circle${shown ? ' has-photo' : ''}`}>
            {shown
              // eslint-disable-next-line @next/next/no-img-element
              ? <img src={shown} alt="Aperçu de votre photo de profil" />
              : <span className="photo-initials">{initials}</span>}
            <span className="photo-badge"><Camera size={16} /></span>
          </span>
          <span className="photo-cta">{shown ? 'Choisir une autre photo' : 'Choisir une photo'}</span>
          <span className="field-hint">JPEG, PNG ou WebP · 5 Mo maximum</span>
        </label>
        <input
          ref={input}
          id="profile-photo"
          name="photo"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          className="photo-input"
          onChange={onPick}
          data-testid="input-photo"
        />
        <SaveButton disabled={!hasFile} />
      </form>
      <p className="form-foot">
        <Link href="/dashboard" className="text-link" data-testid="link-skip-photo">Ignorer pour le moment</Link>
      </p>
    </>
  );
}
