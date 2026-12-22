import type { ReactNode } from 'react';

export function Title({ title, text, children }: { title: string; text: string; children?: ReactNode }) {
  return (
    <div className="ttl">
      <div><h1>{title}</h1><p>{text}</p></div>
      {children && <div className="acts">{children}</div>}
    </div>
  );
}
