"use client";

import React from "react";
import { PageWrapper } from "../components/layout/PageWrapper";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api-client";
import { useAuth } from "../lib/auth";
import Link from "next/link";
import { Plus, Video, Calendar, Clock, ArrowRight, Loader2, Sparkles, Folder } from "lucide-react";

export default function DashboardPage() {
  const { user, activeWorkspace } = useAuth();

  const { data: projects, isLoading } = useQuery({
    queryKey: ["recent-projects", activeWorkspace?.id],
    queryFn: () => api.projects.list(),
    // The backend requires an x-workspace-id header; wait until it's loaded
    enabled: !!activeWorkspace,
  });

  const formatDate = (dateStr: string) => {
    return new Date(dateStr).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric"
    });
  };

  return (
    <PageWrapper requireAuth={true}>
      <div className="space-y-8">
        {/* Welcome Banner */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-border pb-6">
          <div>
            <h1 className="text-xl font-bold text-text-primary flex items-center gap-2">
              <span>Welcome back,</span>
              <span className="text-accent">{user?.email.split("@")[0]}</span>
            </h1>
            <p className="text-xs text-text-secondary mt-1">Select an existing video or initiate a new generation below.</p>
          </div>

          <Link
            href="/generate"
            className="inline-flex items-center justify-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover"
          >
            <Plus className="h-4 w-4" />
            <span>New Video</span>
          </Link>
        </div>

        {/* Content Body */}
        {isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-accent" />
              <span className="text-xs text-text-secondary">Loading workspace registry...</span>
            </div>
          </div>
        ) : !projects || projects.length === 0 ? (
          /* Empty State */
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-border bg-surface p-12 text-center max-w-2xl mx-auto mt-8">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-accent/15 border border-accent/30 text-accent mb-4">
              <Sparkles className="h-6 w-6 animate-pulse" />
            </div>
            <h3 className="text-sm font-semibold text-text-primary">Create your first video</h3>
            <p className="text-xs text-text-secondary mt-1 max-w-sm">
              Provide a title, complete narrative script, and custom aspects to begin composing professional short-form videos automatically.
            </p>
            <Link
              href="/generate"
              className="mt-6 inline-flex items-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Video</span>
            </Link>
          </div>
        ) : (
          /* Recent Projects Grid */
          <div className="space-y-6">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
                Recent Projects
              </h2>
              <Link 
                href="/projects" 
                className="text-xs font-medium text-accent hover:underline flex items-center gap-1"
              >
                <span>View all</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {projects.slice(0, 6).map((project) => (
                <Link
                  key={project.id}
                  href={`/projects/${project.id}`}
                  className="group flex flex-col justify-between rounded-lg border border-border bg-surface p-5 hover:border-accent/40 hover:bg-surface-raised/40 transition-all duration-200"
                >
                  <div className="space-y-3">
                    {/* Top Row: visual ratio card placeholder */}
                    <div className="relative rounded overflow-hidden aspect-video bg-background border border-border/50 flex items-center justify-center text-text-muted transition-colors group-hover:border-border">
                      <Video className="h-8 w-8 text-text-muted/40 group-hover:scale-115 transition-transform" />
                      <div className="absolute top-2 right-2 rounded bg-surface-raised border border-border px-1.5 py-0.5 text-[9px] font-mono uppercase tracking-wider">
                        {project.aspect_ratio}
                      </div>
                    </div>

                    <div>
                      <h3 className="text-sm font-semibold text-text-primary group-hover:text-accent transition-colors truncate">
                        {project.title}
                      </h3>
                      <p className="text-[10px] text-text-secondary line-clamp-2 mt-1 min-h-[32px] font-mono leading-relaxed">
                        {project.script}
                      </p>
                    </div>
                  </div>

                  {/* Footer Stats */}
                  <div className="flex items-center justify-between border-t border-border/50 pt-3 mt-4 text-[10px] text-text-muted">
                    <div className="flex items-center gap-3">
                      <div className="flex items-center gap-1">
                        <Clock className="h-3 w-3" />
                        <span>{project.duration}s</span>
                      </div>
                      <div className="capitalize">{project.style}</div>
                    </div>
                    <div className="flex items-center gap-1">
                      <Calendar className="h-3 w-3" />
                      <span>{formatDate(project.created_at)}</span>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
