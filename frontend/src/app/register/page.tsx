"use client";

import React from "react";
import { RegisterForm } from "../../components/auth/RegisterForm";
import { WaitlistForm } from "../../components/auth/WaitlistForm";
import { PageWrapper } from "../../components/layout/PageWrapper";

// On deployments without a backend (e.g. the Vercel marketing deploy),
// account creation becomes a waitlist signup instead.
const WAITLIST_MODE = process.env.NEXT_PUBLIC_WAITLIST_MODE === "true";

export default function RegisterPage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="flex flex-col items-center justify-center min-h-[80vh]">
        {WAITLIST_MODE ? <WaitlistForm /> : <RegisterForm />}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
