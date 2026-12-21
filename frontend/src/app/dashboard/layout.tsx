import type { ReactNode } from 'react';
import '@fontsource-variable/inter';
import './dashboard.css';

// Le dashboard a sa propre feuille de style (préfixée .dash) et sa police Inter.
export default function DashboardLayout({ children }: { children: ReactNode }) {
  return children;
}
