import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { REFRESH_COOKIE } from '@/lib/constants';

export default async function Home() {
  const session = (await cookies()).has(REFRESH_COOKIE);
  redirect(session ? '/dashboard' : '/register');
}
