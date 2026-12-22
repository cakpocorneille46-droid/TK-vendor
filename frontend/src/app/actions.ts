'use server';

import { redirect } from 'next/navigation';
import { cookies } from 'next/headers';
import { z } from 'zod';
import { ACCESS_COOKIE, REFRESH_COOKIE } from '@/lib/constants';
import { django } from '@/lib/django';
import { errorMessage, fieldLabel } from '@/lib/errors';
import { clearSession, saveSession, setPending } from '@/lib/session';
import type {
  AuthSession,
  FormState,
  MessageResult,
  OperatorProfileUpdateResult,
  RegisterResult,
  VerificationRequired,
} from '@/lib/types';

const text = (data: FormData, key: string) => String(data.get(key) ?? '').trim();
const email = z.string().email();
const code = z.string().regex(/^[0-9]{6}$/);
const password = z.string().min(8);

export async function registerAction(_: FormState, data: FormData): Promise<FormState> {
  const values = { email: text(data, 'email') };
  const pwd = String(data.get('password') ?? '');
  if (!email.safeParse(values.email).success || !password.safeParse(pwd).success) {
    return { error: 'Saisissez une adresse e-mail valide et un mot de passe d’au moins 8 caractères.', values };
  }
  const res = await django<RegisterResult>('/v1/accounts/auth/register/', {
    method: 'POST',
    body: { email: values.email, password: pwd },
  });
  if (!res.ok) return { error: errorMessage(res.data, 'Nous n’avons pas pu créer votre compte.'), values };
  if (!res.data.ok) return { error: res.data.message || 'Nous n’avons pas pu créer votre compte.', values };
  await setPending(res.data.email || values.email, res.data.email_sent);
  redirect('/verify-email');
}

export async function verifyAction(_: FormState, data: FormData): Promise<FormState> {
  const values = { email: text(data, 'email') };

  if (data.get('intent') === 'resend') {
    if (!email.safeParse(values.email).success) return { error: 'Saisissez votre adresse e-mail.', values };
    const res = await django<MessageResult>('/v1/accounts/auth/resend_code/', {
      method: 'POST',
      body: { email: values.email },
    });
    if (!res.ok || res.data.ok === false) {
      return { error: errorMessage(res.data, 'Le code n’a pas pu être renvoyé.'), values };
    }
    return {
      success: res.data.message || 'Si cette adresse peut recevoir un code, un nouveau message vient d’être envoyé.',
      values,
    };
  }

  const otp = text(data, 'code');
  if (!email.safeParse(values.email).success || !code.safeParse(otp).success) {
    return { error: 'Saisissez votre adresse e-mail et le code à six chiffres.', values };
  }
  const res = await django<AuthSession>('/v1/accounts/auth/verify/', {
    method: 'POST',
    body: { email: values.email, code: otp },
  });
  if (!res.ok) return { error: errorMessage(res.data, 'Code invalide ou expiré.'), values };
  if (!res.data.ok || !res.data.access || !res.data.refresh) {
    return { error: 'La vérification n’a pas abouti. Vérifiez le code et réessayez.', values };
  }
  await saveSession(res.data.access, res.data.refresh);
  redirect(res.data.profile_status.is_complete ? '/dashboard' : '/profile/setup');
}

export async function loginAction(_: FormState, data: FormData): Promise<FormState> {
  const values = { email: text(data, 'email') };
  const pwd = String(data.get('password') ?? '');
  if (!email.safeParse(values.email).success || !pwd) {
    return { error: 'Saisissez votre adresse e-mail et votre mot de passe.', values };
  }
  const res = await django<AuthSession & VerificationRequired>('/v1/accounts/auth/login/', {
    method: 'POST',
    body: { email: values.email, password: pwd },
  });
  if (res.status === 403 && res.data.redirect?.includes('verify')) {
    await setPending(res.data.email || values.email);
    redirect('/verify-email');
  }
  if (!res.ok) return { error: errorMessage(res.data, 'Adresse e-mail ou mot de passe incorrect.'), values };
  if (!res.data.ok || !res.data.access || !res.data.refresh) {
    return { error: 'La connexion n’a pas abouti. Réessayez.', values };
  }
  await saveSession(res.data.access, res.data.refresh);
  redirect(res.data.profile_status.is_complete ? '/dashboard' : '/profile/setup');
}

export async function forgotPasswordAction(_: FormState, data: FormData): Promise<FormState> {
  const values = { email: text(data, 'email') };
  if (!email.safeParse(values.email).success) {
    return { error: 'Saisissez une adresse e-mail valide.', values, stage: 'request' };
  }

  if (data.get('stage') !== 'reset') {
    const res = await django<MessageResult>('/v1/accounts/auth/forgot_password/', {
      method: 'POST',
      body: { email: values.email },
    });
    if (!res.ok || res.data.ok === false) {
      return { error: errorMessage(res.data, 'La demande n’a pas pu aboutir.'), values, stage: 'request' };
    }
    return {
      success: res.data.message || 'Si cette adresse correspond à un compte, un code de réinitialisation a été envoyé.',
      values,
      stage: 'reset',
    };
  }

  const otp = text(data, 'code');
  const pwd = String(data.get('new_password') ?? '');
  if (!code.safeParse(otp).success || !password.safeParse(pwd).success) {
    return { error: 'Saisissez le code à six chiffres et un mot de passe d’au moins 8 caractères.', values, stage: 'reset' };
  }
  const res = await django<MessageResult>('/v1/accounts/auth/reset_password/', {
    method: 'POST',
    body: { email: values.email, code: otp, new_password: pwd },
  });
  if (!res.ok || res.data.ok === false) {
    return { error: errorMessage(res.data, 'Le mot de passe n’a pas été modifié.'), values, stage: 'reset' };
  }
  return {
    success: res.data.message || 'Votre mot de passe a été modifié. Vous pouvez vous connecter.',
    values,
    stage: 'reset',
    done: true,
  };
}

export async function updateProfileAction(_: FormState, data: FormData): Promise<FormState> {
  const values = {
    first_name: text(data, 'first_name'),
    last_name: text(data, 'last_name'),
    phone: text(data, 'phone'),
    country: text(data, 'country'),
  };
  const countryId = Number(values.country);
  if (!Number.isInteger(countryId) || countryId <= 0) {
    return { error: 'Veuillez sélectionner un pays dans la liste.', values };
  }
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) redirect('/login');

  const res = await django<OperatorProfileUpdateResult>('/v1/accounts/profile/me/', {
    method: 'PATCH',
    token,
    body: { last_name: values.last_name, first_name: values.first_name, phone: values.phone, country: countryId },
  });
  if (res.status === 401) redirect('/session/expired');
  if (!res.ok || !res.data.ok) {
    return {
      error: res.ok
        ? 'Le profil n’a pas été enregistré. Vérifiez les informations puis réessayez.'
        : errorMessage(res.data),
      values,
    };
  }
  // Profil complet : on passe à l'étape photo (facultative) avant le dashboard.
  if (res.data.profile_status.is_complete) redirect('/profile/photo');
  const missing = res.data.profile_status.missing_fields.map(fieldLabel).join(', ');
  return { error: `Profil incomplet : ${missing || 'certains champs sont encore requis.'}`, values };
}

const PHOTO_FIELD = 'photo';
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const PHOTO_MAX_BYTES = 5 * 1024 * 1024;

export async function uploadPhotoAction(_: FormState, data: FormData): Promise<FormState> {
  const file = data.get('photo');
  if (!(file instanceof File) || file.size === 0) {
    return { error: 'Choisissez une photo, ou ignorez cette étape.' };
  }
  if (!PHOTO_TYPES.includes(file.type)) {
    return { error: 'Format non accepté. Utilisez une image JPEG, PNG ou WebP.' };
  }
  if (file.size > PHOTO_MAX_BYTES) {
    return { error: 'Cette image dépasse 5 Mo. Choisissez-en une plus légère.' };
  }
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) redirect('/login');

  const body = new FormData();
  body.append(PHOTO_FIELD, file, file.name || 'photo.jpg');
  const res = await django<OperatorProfileUpdateResult>('/v1/accounts/profile/me/', {
    method: 'PATCH',
    token,
    formData: body,
  });
  if (res.status === 401) redirect('/session/expired');
  if (!res.ok) return { error: errorMessage(res.data, 'La photo n’a pas pu être enregistrée. Réessayez ou ignorez cette étape.') };
  redirect('/dashboard');
}

export async function logoutAction() {
  // On révoque aussi la session côté Django ; un échec n'empêche pas de se déconnecter ici.
  const jar = await cookies();
  const refresh = jar.get(REFRESH_COOKIE)?.value;
  const token = jar.get(ACCESS_COOKIE)?.value;
  if (refresh) await django('/v1/accounts/auth/logout/', { method: 'POST', token, body: { refresh } });
  await clearSession();
  redirect('/login');
}
