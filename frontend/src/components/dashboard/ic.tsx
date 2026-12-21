import type { LucideIcon } from 'lucide-react';

/**
 * Icône Lucide avec la même règle de trait que le HTML d'origine :
 * épaisseur = 24 / taille (soit ~1 px à l'écran), ×1,08 dans le menu latéral.
 */
export function Ic({ as: Icon, size, nav = false }: { as: LucideIcon; size: number; nav?: boolean }) {
  return <Icon size={size} strokeWidth={(24 / size) * (nav ? 1.08 : 1)} aria-hidden="true" />;
}
