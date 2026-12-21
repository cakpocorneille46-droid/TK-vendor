// Données de démonstration, identiques à celles du HTML de référence.
// Elles seront remplacées par les vraies données de l'API (ventes, stock, retraits) plus tard.

export const SOLDE = 168000;

export const fm = (n: number) => n.toLocaleString('fr-FR').replace(/[\u202f\u00a0]/g, ' ');

export const SERIE: { jour: string; hauteur: number }[] = [
  { jour: 'Mer. 7', hauteur: 55.02 },
  { jour: 'Jeu. 8', hauteur: 62.88 },
  { jour: 'Ven. 9', hauteur: 70.74 },
  { jour: 'Sam. 10', hauteur: 60.26 },
  { jour: 'Dim. 11', hauteur: 89.08 },
  { jour: 'Lun. 12', hauteur: 96.94 },
  { jour: 'Mar. 13', hauteur: 115.28 },
];

export const TARIFS: {
  forfait: string;
  prix: number;
  part: number;
  vendus: number;
  dispo: number;
  jauge: number;
  stockBas?: boolean;
}[] = [
  { forfait: '1 heure', prix: 200, part: 180, vendus: 800, dispo: 80, jauge: 6, stockBas: true },
  { forfait: '3 heures', prix: 400, part: 360, vendus: 500, dispo: 450, jauge: 30.08 },
  { forfait: '24 heures', prix: 600, part: 540, vendus: 100, dispo: 200, jauge: 42.88 },
];

export const RETRAITS = [
  { montant: '30 000', detail: '13 oct. 2026 · 15:20 · MTN', statut: 'En cours' },
  { montant: '100 000', detail: '11 oct. 2026 · 10:08 · MTN', statut: 'Versé' },
  { montant: '80 000', detail: '9 oct. 2026 · 09:35 · MTN', statut: 'Versé' },
];

export const COULEURS_OPERATEUR: Record<string, string> = {
  MTN: '#f5ce52',
  Moov: '#dde8f3',
  Celtiis: '#eee1d9',
};

export const VENTES = [
  { ref: 1400, heure: '18:42', forfait: '1 heure', operateur: 'MTN', client: 200, part: 180 },
  { ref: 1399, heure: '18:39', forfait: '3 heures', operateur: 'Moov', client: 400, part: 360 },
  { ref: 1398, heure: '18:35', forfait: '24 heures', operateur: 'Celtiis', client: 600, part: 540 },
  { ref: 1397, heure: '18:31', forfait: '1 heure', operateur: 'MTN', client: 200, part: 180 },
  { ref: 1396, heure: '18:27', forfait: '3 heures', operateur: 'MTN', client: 400, part: 360 },
];
