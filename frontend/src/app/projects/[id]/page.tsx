"use client";

import React, { useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api-client";
import { useAuth } from "../../../lib/auth";
import { PageWrapper } from "../../../components/layout/PageWrapper";
import { Loader2 } from "lucide-react";

export default function ProjectRedirectPage() {
  const params = useParams();
  const router = useRouter();
  const projectId = params.id as string;
  const { activeWorkspace } = useAuth();

  const { data: jobs, isLoading } = useQuery({
    queryKey: ["project-jobs", projectId, activeWorkspace?.id],
    queryFn: () => api.jobs.list(),
    // The backend requires an x-workspace-id header; wait until it's loaded
    enabled: !!activeWorkspace,
  });

  useEffect(() => {
    if (!isLoading && jobs) {
      // Find latest job for this project
      const projectJobs = jobs.filter(j => j.project_id === projectId);
      if (projectJobs.length > 0) {
        // Sort by created_at descending (string sort is sufficient for ISO strings)
        projectJobs.sort((a, b) => b.created_at.localeCompare(a.created_at));
        router.replace(`/jobs/${projectJobs[0].id}`);
      } else {
        // No job has been triggered for this project yet, trigger a new one or go to home
        router.replace("/");
      }
    }
  }, [jobs, isLoading, projectId, router]);

  return (
    <PageWrapper requireAuth={false}>
      <div className="flex h-64 items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="h-6 w-6 animate-spin text-accent" />
          <span className="text-xs text-text-secondary">Resolving project generation job...</span>
        </div>
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
