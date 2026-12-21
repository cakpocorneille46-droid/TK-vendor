# Spécification du projet : vente de tickets WiFi en ligne

> **Dernière mise à jour : 21 octobre 2026**, après lecture complète du code. Le détail case par case est dans `todo.md`.

## 1. L'idée en une phrase

Une plateforme qui permet aux **exploitants de WiFi zones** de vendre leurs tickets de connexion en ligne, sans être présents. Leurs clients **achètent leur ticket directement par Mobile Money**, au lieu de l'acheter à la main auprès de l'exploitant. Lancement au **Bénin uniquement** pour l'instant, comme alternative à Ticket WiFi Zone.

---

## 2. Le contexte : comment fonctionne une WiFi zone

- L'exploitant possède déjà un **routeur** configuré en hotspot, avec un **portail captif** (la page de connexion).
- Le client se connecte au WiFi, est redirigé vers cette page et y saisit un **code ticket**.
- Le routeur vérifie le code dans sa propre base et ouvre l'accès selon le profil associé (durée, volume, vitesse).
- Les tickets sont **générés dans le routeur**, puis exportés en fichier par l'exploitant.
- Aujourd'hui, l'exploitant vend ces tickets **à la main**.

---

## 3. Le principe d'intégration

### Parcours de l'exploitant

1. Il s'inscrit sur notre plateforme.
2. Il crée sa ou ses WiFi zone(s) et fixe les tarifs de chacune.
3. Il charge ses tickets (import de fichiers issus du routeur).
4. Il suit ses ventes sur un tableau de bord.
5. Il demande son retrait et reçoit l'argent sur son Mobile Money.

L'exploitant **ne change rien** à son installation. Il ajoute simplement un **bouton « Acheter un ticket »** sur sa page de connexion.


### Parcours du client

1. Le client arrive sur le portail captif de l'exploitant.
2. Il clique sur « Acheter un ticket ».
3. Il est redirigé vers **notre page de vente**, avec dans l'adresse un **identifiant** qui désigne la WiFi zone d'origine (et donc son exploitant). C'est l'identifiant public de la zone.
4. Notre page affiche les **offres de cet exploitant précis**.
5. Le client choisit une offre et paie par Mobile Money.
6. Il reçoit son code **sur cette même page**.



---

## 4. Le principe directeur :

C'est la plateforme qui vend et qui encaisse. Le client et l'exploitant n'ont de contrat qu'avec elle.

- Le client paie **100 % du prix** à la plateforme.
- La **comptabilité interne** est la seule vérité sur l'argent : pour chaque vente, elle enregistre la part due à l'exploitant et la part de la plateforme, avec une séparation nette entre l'argent de la plateforme et l'argent dû aux exploitants.
- Les moyens d'encaisser et de verser de l'argent sont des **détails d'exécution**, branchés derrière une couche d'abstraction et choisis selon le pays.

---

## 5. Le modèle économique

| Élément                                              | Valeur                                                                          |
|------------------------------------------------------|---------------------------------------------------------------------------------|
| Commission de la plateforme                          | 12 %                                                                            |
| Part reversée à l'exploitant                         | 88 %                                                                            |
| Frais d'encaissement,frais de reversement            | à la charge de la plateforme                                                    |
| **Marge nette de la plateforme**                     | **12 % − frais d'encaissement, par vente**                                      |
| Retraits                                             | Gratuits pour l'exploitant                                                      |

**Règle de calcul :** la part de la plateforme est arrondie à l'entier le plus proche, l'exploitant reçoit le reste. Les deux parts font donc toujours exactement le prix. Le taux appliqué est celui du pays de l'exploitant au moment de la livraison, puis il est figé dans le cahier de compte.

---

## 6. Les choix arrêtés

- **Marché :** Bénin uniquement pour le lancement.
- **Moyen de paiement côté client :** Mobile Money.
- **Retraits :** versés à l'exploitant sur son Mobile Money, déclenchés depuis notre plateforme.
- **Technique :** Backend(Python, Django + DRF) et Frontend (Next JS).

---

## 7. Les trois défis techniques

1. **Ne jamais donner deux fois le même ticket.** C'est un problème de concurrence : deux clients qui paient au même instant doivent recevoir deux tickets différents. La garantie doit venir de la **base de données** (verrous, contraintes d'unicité), pas seulement du code.
2. **Gérer les confirmations de paiement répétées ou perdues.** Une même notification reçue plusieurs fois ne doit livrer qu'un seul ticket (traitement idempotent), et un mécanisme de rattrapage doit retrouver les paiements dont la notification n'est jamais arrivée.
3. **Une page d'achat très légère.** Les clients sont sur des connexions faibles et des téléphones modestes.

---

## 8. Architecture

### Découpage du code du backend

| Application | Rôle                                                                                                                                 |
|-------------|--------------------------------------------------------------------------------------------------------------------------------------|
| `core`      | Pays (configuration) et prestataires de paiement                                                                                     |
| `accounts`  | Exploitants : inscription, authentification et gestion du profil                                                                     |
| `catalog`   | WiFi zones, tarifs, tickets, import                                                                                                  |
| `payments`  | Module d'encaissement, volontairement **aveugle** : il encaisse sur demande et annonce seulement qu'un paiement est confirmé ou pas  |
| `sales`     | Commandes, livraison du ticket, cahier de compte, notifications à l'exploitant                                                       |
| `payouts`   | gère des demandes de retraits et historiques de retraits (tout ce qui est reversement à l'expoitant)                                 |

