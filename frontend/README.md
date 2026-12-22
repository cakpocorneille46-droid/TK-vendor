# Portail exploitant WiFi (Ticket+) — Next.js

Migration du portail Vite/Express vers un projet Next.js unique (App Router).
Le backend Django reste la source de vérité (comptes, JWT, e-mails, profils).

## Démarrer

```bash
npm ci
cp .env.example .env.local   # DJANGO_API_URL=http://127.0.0.1:8000 (domaine seul, sans /api)
npm run dev
```

## Architecture

```
src/
├─ middleware.ts          protège /dashboard et /profile/*, renouvelle la session
├─ app/
│  ├─ actions.ts          Server Actions : register, verify/resend, login, forgot/reset, profil, logout
│  ├─ (auth)/             register, verify-email, login, forgot-password
│  ├─ (onboarding)/       profile/setup, profile/photo
│  ├─ dashboard/          pages de l'exploitant, actions.ts et dashboard.css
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

## Parcours

- Inscription → vérification e-mail → profil (`/profile/setup`) → photo facultative → dashboard.
- La photo est réduite dans le navigateur (640 px max) puis envoyée en PATCH multipart sur `/v1/accounts/profile/me/`.
- Le dashboard lit uniquement l'API : vue d'ensemble, ventes, tickets, tarifs, retraits, WiFi zones, notifications, paramètres.
- La zone choisie dans l'en-tête est gardée dans le cookie `wifi_zone` (vide = toutes les zones).

## À savoir

- La session (15 min) est renouvelée toute seule dans `middleware.ts`, jusqu'à 7 jours sans visite. Les requêtes simultanées partagent le même renouvellement, gardé en mémoire : avec plusieurs instances Next.js, il faut des sessions « collantes » côté répartiteur.
- `docs/openapi.yaml` couvre les comptes. L'API complète est décrite par Swagger en développement : `http://127.0.0.1:8000/api/docs/`.
- La page d'achat du client n'est pas ici : elle est servie par Django (`backend/src/sales/shop_views.py`).
