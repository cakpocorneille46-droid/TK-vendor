# Portail exploitant WiFi (Ticket+) — Next.js

Migration du portail Vite/Express vers un projet Next.js unique (App Router).
Le backend Django reste la source de vérité (comptes, JWT, e-mails, profils).

## Démarrer

```bash
pnpm install          # ou npm install
cp .env.example .env.local   # DJANGO_API_URL=http://127.0.0.1:8000 (domaine seul, sans /api)
pnpm dev
```

## Architecture

```
src/
├─ middleware.ts          protège /dashboard et /profile/* (cookie absent → /login)
├─ app/
│  ├─ actions.ts          Server Actions : register, verify/resend, login, forgot/reset, profil, logout
│  ├─ (auth)/             register, verify-email, login, forgot-password
│  ├─ (portal)/           profile/setup, dashboard (Server Components)
│  └─ session/expired/    route qui supprime les cookies après un 401 Django
├─ components/            layout, bouton d'envoi, formulaires clients
└─ lib/
   ├─ django.ts           fetch serveur vers Django (DJANGO_API_URL + /api)
   ├─ session.ts          cookies httpOnly (access, refresh, e-mail en attente)
   ├─ errors.ts, types.ts
docs/openapi.yaml         contrat de l'API Django (référence)
```

## Ce qui change par rapport à l'ancienne version

- Plus d'Express ni de proxy : Next.js appelle Django côté serveur, sans CORS.
- Les JWT sont dans des cookies `httpOnly` (plus de `localStorage`).
- Les redirections se font côté serveur (middleware + `redirect()`), sans flash.
- Les formulaires utilisent des Server Actions (`useActionState`), sans TanStack Query ni Orval.

## Onboarding et dashboard

- Parcours : inscription → vérification e-mail → profil (`/profile/setup`) → **photo de profil, facultative** (`/profile/photo`) → dashboard.
- La photo est réduite dans le navigateur (640 px max) avant envoi, puis envoyée en PATCH multipart (champ `photo`) sur `/v1/accounts/profile/me/`. **Ce contrat n'est pas dans `docs/openapi.yaml` : à confirmer côté Django** (constante `PHOTO_FIELD` dans `actions.ts`).
- Le dashboard (`/dashboard`) reprend fidèlement `dashboard-wifi-fidele.html`. Son CSS est dans `app/dashboard/dashboard.css`, préfixé `.dash`. Les chiffres sont des données de démonstration (`components/dashboard/data.ts`).

## À savoir

- Le refresh du token n'est pas branché : le contrat OpenAPI ne décrit pas d'endpoint de refresh.
  À l'expiration de l'accès (cookie de 24 h ou 401 Django), l'opérateur est renvoyé vers /login.
  Le cookie `wifi_refresh` est déjà stocké pour l'ajouter dans `lib/session.ts`.
- En local, le code de vérification e-mail s'affiche dans les logs du workflow Django.
