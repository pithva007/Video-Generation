"use client";

import React from "react";
import { RegisterForm } from "../../components/auth/RegisterForm";
import { PageWrapper } from "../../components/layout/PageWrapper";

export default function RegisterPage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="flex flex-col items-center justify-center min-h-[80vh]">
        <RegisterForm />
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
