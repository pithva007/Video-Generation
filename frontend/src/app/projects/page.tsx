"use client";

import React from "react";
import { PageWrapper } from "../../components/layout/PageWrapper";
import { ProjectTable } from "../../components/projects/ProjectTable";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api-client";
import { useAuth } from "../../lib/auth";
import { Loader2, FolderOpen, Plus } from "lucide-react";
import Link from "next/link";

export default function ProjectsPage() {
  const { activeWorkspace } = useAuth();
  const { data: projects, isLoading, refetch } = useQuery({
    queryKey: ["projects", activeWorkspace?.id],
    queryFn: () => api.projects.list(),
    // The backend requires an x-workspace-id header; wait until it's loaded
    enabled: !!activeWorkspace,
  });

  return (
    <PageWrapper requireAuth={false}>
      <div className="space-y-6">
        {/* Title Header */}
        <div className="flex items-center justify-between border-b border-border pb-4">
          <div className="flex items-center gap-2">
            <FolderOpen className="h-5 w-5 text-accent" />
            <h1 className="h-display text-[clamp(26px,4vw,38px)] text-text-primary">Projects Archive</h1>
          </div>
          
          <Link
            href="/generate"
            className="flex items-center gap-1.5 rounded-card bg-accent px-3.5 pt-1.5 pb-1 font-display text-[14px] font-extrabold uppercase text-accent-ink transition-all hover:brightness-110"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Create Project</span>
          </Link>
        </div>

        {isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-accent" />
              <span className="text-xs text-text-secondary">Loading project registry...</span>
            </div>
          </div>
        ) : (
          <ProjectTable 
            initialProjects={projects || []} 
            onDeleteSuccess={() => refetch()} 
          />
        )}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
