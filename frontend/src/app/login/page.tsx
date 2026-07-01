"use client";

import React from "react";
import { LoginForm } from "../../components/auth/LoginForm";
import { PageWrapper } from "../../components/layout/PageWrapper";

export default function LoginPage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="flex flex-col items-center justify-center min-h-[80vh]">
        <LoginForm />
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
