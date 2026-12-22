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
  country?: number | null;
};

export type OperatorProfile = {
  profile_id?: string;
  country?: number | null;
  photo_url?: string | null;
  last_name?: string;
  first_name?: string;
  phone?: string;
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
export type Country = { id: number; code: string; name: string; currency: string; language: string };

export type FormState = {
  error?: string;
  success?: string;
  values?: Record<string, string>;
  stage?: 'request' | 'reset';
  done?: boolean;
};

export type Zone = {
  public_id: string;
  name: string;
  city: string;
  area: string;
  is_active: boolean;
  currency: string | null;
  plans_count: number;
  sellable_tickets: number;
  purchase_url: string;
};
export type Plan = { id: number; name: string; duration: number; price: number; is_active: boolean; stock: number };
export type StockLine = {
  duration: number;
  available: number;
  inactive: number;
  reserved: number;
  sold: number;
  without_plan: boolean;
  on_sale: number;
  plan: { id: number; name: string; price: number; is_active: boolean } | null;
};
export type Ticket = {
  id: number;
  code: string;
  username: string;
  duration: number;
  status: 'available' | 'reserved' | 'sold';
  is_active: boolean;
  delivered_at: string | null;
};
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };
export type Sale = {
  order_ref: string;
  zone_name: string;
  plan_name: string;
  price: number;
  currency: string;
  owner_share: number;
  network: string;
  created_at: string;
};
export type WaitingOrder = { public_ref: string; zone_name: string; plan_name: string; customer_phone: string; paid_at: string };
type Totals = { count: number; gross: number; owner_share: number; platform_share: number };
export type SalesSummary = {
  start: string;
  end: string;
  totals: Totals;
  previous: Totals;
  by_day: { date: string; count: number; gross: number }[];
  by_network: { network: string; count: number; gross: number }[];
  by_plan: { plan_name: string; duration_minutes: number; count: number }[];
  awaiting_ticket: number;
};
export type Balance = {
  available: number;
  pending: number;
  paid: number;
  currency: string;
  commission_rate: string | number;
  minimum: number;
  networks: string[];
  destination: { network: string; phone: string } | null;
};
export type Payout = {
  public_ref: string;
  amount: number;
  currency: string;
  network: string;
  phone: string;
  status: 'requested' | 'processing' | 'paid' | 'failed';
  status_label: string;
  failure_reason: string;
  created_at: string;
};
export type Notification = { id: number; type: string; message: string; is_read: boolean; created_at: string };
export type ImportLineError = { line: number; message: string };
