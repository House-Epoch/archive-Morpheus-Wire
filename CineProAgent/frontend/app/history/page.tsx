'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

export default function HistoryPage() {
  const router = useRouter();

  useEffect(() => {
    // Redirect to main page - history is now in sidebar
    router.replace('/');
  }, [router]);

  return (
    <div className="h-screen bg-[#020617] flex items-center justify-center">
      <div className="text-slate-500">Redirecting...</div>
    </div>
  );
}

