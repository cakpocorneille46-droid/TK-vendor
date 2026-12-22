# Ticket+

Vente de tickets WiFi par Mobile Money, pour les exploitants de WiFi zones au Bénin.
Le client achète depuis le portail captif ; l'exploitant suit ses ventes et retire son argent.

| Dossier | Rôle |
|---|---|
| `backend/src` | Django : API, page d'achat, paiements, administration |
| `frontend` | Next.js : espace de l'exploitant |

## Essayer en local

Aucun service à installer : la base est SQLite et le paiement est simulé.

Terminal 1, le backend :

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd src
python manage.py migrate
python manage.py create_demo      # exploitant, zones, tickets et ventes d'exemple
python manage.py runserver
```

Terminal 2, l'espace exploitant (http://localhost:3000) :

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

`create_demo` affiche l'adresse d'une page d'achat et le compte à utiliser. Pour partir d'une
base vide, lancez `python manage.py setup_country` à la place, puis inscrivez-vous : le code
de vérification s'affiche dans le terminal du backend.

Les tâches régulières (libérer les tickets non payés, livrer les commandes en attente) ne
tournent pas toutes seules en local : `python manage.py run_periodic_tasks --loop`.

Tests : `python manage.py test`

## Mettre en production

Il faut PostgreSQL, Redis, un compte Brevo (e-mails) et un compte FedaPay.

1. Copier `backend/src/.env.prod.example` en `backend/src/.env` et le remplir.
2. Préparer la base, une fois par version :

   ```bash
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py setup_country --provider fedapay
   ```

3. Créer l'administrateur : définir `DJANGO_SUPERUSER_EMAIL` et `DJANGO_SUPERUSER_PASSWORD`,
   puis `python manage.py create_superuser`.
4. Garder ces quatre programmes en marche :

   ```bash
   gunicorn config.wsgi --bind 127.0.0.1:8000 --workers 3
   celery -A config worker
   celery -A config beat
   npm run build && npm start        # dans frontend/, avec DJANGO_API_URL=http://127.0.0.1:8000
   ```

5. Placer devant un serveur web en HTTPS, sur un seul domaine. Il doit transmettre
   `Host`, `X-Forwarded-Proto` et **remplacer** `X-Forwarded-For` par l'adresse du visiteur :

   | Chemin | Destination |
   |---|---|
   | `/api/`, `/admin/`, `/acheter/`, `/commande/`, `/static/` | Django, port 8000 |
   | `/media/` | le dossier `backend/src/media` |
   | tout le reste | Next.js, port 3000 |

   Ajouter `127.0.0.1` à `ALLOWED_HOSTS` (appels internes de Next.js) et définir
   `DJANGO_PUBLIC_URL=https://votre-domaine` pour Next.js (photos de profil).

6. Chez FedaPay, créer un webhook vers `https://votre-domaine/api/v1/payments/webhooks/fedapay/`,
   limité aux événements `transaction.*`, et reporter son secret dans `.env`.
7. Rester en `FEDAPAY_ENVIRONMENT=sandbox` tant qu'un achat **et** un retrait d'essai n'ont pas
   réussi avec chaque réseau, puis passer en `live`.

## À savoir

- **Retraits** : par défaut en production, un administrateur les envoie depuis l'administration
  (menu « retraits »). `PAYOUTS_AUTO_SEND=True` les envoie dès la demande.
- **Remboursements** : ils ne sont pas gérés. Un paiement remboursé chez FedaPay n'est pas
  déduit du solde de l'exploitant.
- **Commission, retrait minimum, réseaux** : dans l'administration, menu « pays ».
