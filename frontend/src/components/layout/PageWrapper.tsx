"use client";

import React, { ReactNode, useEffect } from "react";
import { useAuth } from "../../lib/auth";
import { useRouter } from "next/navigation";
import { Header } from "./Header";
import { Loader2 } from "lucide-react";

interface PageWrapperProps {
  children: ReactNode;
  requireAuth?: boolean;
}

export function PageWrapper({ children, requireAuth = true }: PageWrapperProps) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && requireAuth && !user) {
      router.push(`/login?redirect=${encodeURIComponent(window.location.pathname)}`);
    }
  }, [user, isLoading, requireAuth, router]);

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background text-text-primary">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="h-8 w-8 animate-spin text-accent" />
          <span className="text-sm font-medium text-text-secondary">Loading Studio...</span>
        </div>
      </div>
    );
  }

  if (requireAuth && !user) {
    return null; // Let the useEffect redirect do its work
  }

  return (
    <div className="min-h-screen bg-background text-text-primary flex flex-col">
      {requireAuth && <Header />}
      {/* z-1 keeps page content above the fixed film-grain overlay (z-5, non-interactive). */}
      <main className="relative z-[1] flex-1 mx-auto w-full max-w-[1360px] px-5 py-14 sm:px-6 lg:px-12">
        {children}
      </main>
    </div>
  );
}
