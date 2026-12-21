// Types alignés sur docs/openapi.yaml (contrat du backend Django).
export type ProfileStatus = {
  is_complete: boolean;
  missing_fields: string[];
  completion_percentage: number;
};

export type OperatorUser = {
  id: number;
  email: string;
  is_verify: boolean;
  is_superuser: boolean;
  pays?: number | null;
  country?: number | null;
};

export type OperatorProfile = {
  profile_id?: string;
  country?: number | null;
  pays?: number | null;
  photo_url?: string | null;
  nom?: string;
  prenom?: string;
  telephone?: string;
};

export type RegisterResult = { ok: boolean; message: string; email: string; email_sent: boolean };
export type MessageResult = { ok?: boolean; message?: string };
export type AuthSession = {
  ok: boolean;
  access: string;
  refresh: string;
  user: OperatorUser;
  profile_status: ProfileStatus;
  redirect: string;
};
export type VerificationRequired = { ok?: boolean; error?: string; redirect?: string; email?: string };
export type OperatorProfileResult = {
  user: OperatorUser;
  profile: OperatorProfile;
  profile_status: ProfileStatus;
  redirect: string;
};
export type OperatorProfileUpdateResult = {
  ok: boolean;
  profile: OperatorProfile;
  profile_status: ProfileStatus;
  redirect: string;
};
export type Country = { id: number; code: string; nom: string; devise: string; langue: string };

export type FormState = {
  error?: string;
  success?: string;
  values?: Record<string, string>;
  stage?: 'request' | 'reset';
  done?: boolean;
};
