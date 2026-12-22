# Todo : planification du développement

> **Dernière mise à jour : 22 décembre 2026**. 

---

## Phase 0 : cadrer l'encaissement et le versement

- [ ] Consulter un juriste sur les règles qui s'appliquent quand on encaisse de l'argent dont une partie revient à des tiers (Bénin d'abord, puis à refaire pour chaque nouveau pays)
- [ ] Rédiger les conditions de vente (client) et les conditions d'utilisation (exploitant)
- [ ] Définir comment le support traite un client qui a payé sans recevoir son ticket. 

## Phase 1 : les fondations

- [x] Concevoir le modèle de données : exploitants, WiFi zones, tarifs, tickets, commandes, encaissements
- [x] Concevoir le modèle de données des **retraits**
- [x] Concevoir la comptabilité interne, **écriture par vente**
- [x] Mémoriser le pays et le moyen d'encaissement de chaque transaction.
- [x] Prévoir une configuration par pays : devise, commission, opérateurs, montant minimum de retrait, langue
- [x] Mettre en place l'inscription et la connexion de l'exploitant 
- [x] Créer la gestion des tarifs (créer, modifier, désactiver une offre)
- [x] Mettre en place l'environnement de développement et de test

## Phase 2 : les tickets

- [x] Définir l'état d'un ticket : disponible, réservé, vendu
- [x] Créer l'import de fichiers
- [x] Gérer les doublons à l'import (tickets déjà importés)
- [x] Gérer les fichiers erronés avec des messages d'erreur clairs
- [x] Afficher à l'exploitant le stock de tickets restant par tarif

## Phase 3 : la page d'achat

- [ ] Étudier la connexion automatique du client selon le type de routeur
- [x] Lire l'identifiant dans l'adresse et retrouver l'exploitant
- [x] Gérer le cas d'un identifiant inconnu ou invalide
- [x] Afficher les offres de l'exploitant concerné
- [ ] Tester sur des téléphones modestes et un réseau lent

## Phase 4 : l'encaissement et la livraison du ticket

- [x] Créer la commande avec une référence interne propre à la plateforme
- [x] Définir les états internes d'un paiement
- [x] Définir la couche « moyen d'encaissement » avec quatre opérations : lancer un paiement, vérifier son état, recevoir une notification, envoyer un versement.
- [x] Écrire le premier connecteur, pour le Bénin, derrière cette couche 
- [x] Traduire les notifications reçues vers les états internes de la plateforme 
- [x] Attribuer un ticket unique, une seule fois, après confirmation
- [x] Appuyer la protection anti-doublon sur la référence interne de la commande
- [x] Traiter les confirmations reçues en double, en retard ou dans le désordre
- [x] Créer le rattrapage pour les paiements dont la confirmation est perdue 
- [x] Enregistrer chaque encaissement dans la comptabilité interne (100 % encaissé, part exploitant, part plateforme)
- [x] Gérer le cas où le stock de tickets est épuisé au moment du paiement
- [ ] Prévoir remboursements et litiges.
- [x] Afficher le ticket au client et lui permettre de le retrouver s'il ferme la page
- [ ] Tester massivement : paiements simultanés, doubles notifications, notifications perdues. 
- [ ] Essayer le connecteur FedaPay avec de vraies clés de test (écrit et testé avec des réponses simulées seulement)
- [ ] Vérifier le comportement avec chaque opérateur Mobile Money

## Phase 5 : le tableau de bord et le solde

- [x] Afficher les ventes de l'exploitant (liste, totaux, période)
- [x] Calculer le solde disponible de l'exploitant à partir de la comptabilité interne
- [x] Mettre en place un contrôle régulier : comparer la comptabilité interne à l'argent réellement reçu
- [x] Vérifier que le solde affiché correspond bien aux paiements encaissés
- [x] Exposer les notifications de l'exploitant

## Phase 6 : les retraits

- [x] Permettre à l'exploitant de renseigner son numéro Mobile Money de retrait
- [x] Créer la demande de retrait
- [x] Définir un montant minimum de retrait, via la configuration du pays
- [x] Vérifier que le montant demandé ne dépasse pas le solde disponible
- [x] Envoyer le versement via le « moyen d'encaissement »
- [x] Suivre l'état d'un retrait : demandé, en cours, réussi, échoué
- [x] Gérer les retraits échoués sans perdre l'argent de l'exploitant
- [x] Journaliser chaque retrait de façon complète
- [x] Mettre en place des garde-fous contre les abus

## Phase 7 : le pilote réel

- [ ] Choisir un ou deux exploitants de confiance
- [ ] Les accompagner pour ajouter le bouton sur leur portail captif
- [ ] Configurer avec eux l'accès à la page d'achat et aux pages de paiement avant connexion
- [ ] Lancer avec de vrais paiements de petit montant
- [ ] Noter tout ce qui coince sur le terrain (réseau, retards, paiements doubles)
- [ ] Corriger, puis décider du lancement plus large

## Plus tard

- [ ] Étudier la connexion automatique du client selon le type de routeur
- [ ] Ajouter un deuxième pays : nouvelle configuration et nouveau connecteur, sans toucher au cœur du produit 


