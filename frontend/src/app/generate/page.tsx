"use client";

import React from "react";
import { GenerateForm } from "../../components/generate/GenerateForm";
import { PageWrapper } from "../../components/layout/PageWrapper";

export default function GeneratePage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="py-6">
        <GenerateForm />
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
