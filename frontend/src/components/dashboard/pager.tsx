import Link from 'next/link';
import { query } from '@/lib/dashboard';

export function Pager({ path, page, size, count, params }: { path: string; page: number; size: number; count: number; params: Record<string, string> }) {
  const pages = Math.ceil(count / size);
  if (pages <= 1) return null;
  const to = (n: number) => path + query({ ...params, page: n });
  return (
    <nav className="pgr" aria-label="Pages">
      {page > 1 ? <Link className="btn s" href={to(page - 1)}>Précédent</Link> : <span />}
      <span>Page {page} sur {pages}</span>
      {page < pages ? <Link className="btn s" href={to(page + 1)}>Suivant</Link> : <span />}
    </nav>
  );
}
