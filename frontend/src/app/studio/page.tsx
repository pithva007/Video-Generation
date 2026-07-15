"use client";

import React from "react";
import { PageWrapper } from "../../components/layout/PageWrapper";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api-client";
import { useAuth } from "../../lib/auth";
import Link from "next/link";
import { Plus, Video, Calendar, Clock, ArrowRight, Loader2, Sparkles, Play } from "lucide-react";

// Warm radial-gradient placeholders for the card thumbnails — cycled by position,
// echoing the mockup's nth-child variation so the grid doesn't read as uniform.
const THUMB_GRADIENTS = [
  "radial-gradient(140% 100% at 20% 0%, #2a2417 0%, #141310 60%)",
  "radial-gradient(140% 100% at 80% 0%, #241f14, #101008 60%)",
  "radial-gradient(140% 100% at 50% 100%, #26200f, #121109 60%)",
];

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
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-6 border-b border-border pb-8">
          <div>
            <h1 className="font-display text-3xl font-semibold tracking-tight">
              Welcome back, <span className="text-accent">{user?.email.split("@")[0]}</span>
            </h1>
            <p className="mt-2.5 text-[14.5px] text-text-secondary">
              Select an existing video or start a new generation below.
            </p>
          </div>

          <Link
            href="/generate"
            className="inline-flex items-center justify-center gap-2 rounded-full bg-accent px-6 py-3 font-display text-[14.5px] font-medium text-background transition-all duration-300 hover:bg-accent-hover hover:-translate-y-px hover:shadow-btn-glow"
          >
            <Plus className="h-3.5 w-3.5" />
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
          <div className="space-y-7">
            <div className="flex items-center justify-between">
              <p className="flex items-center gap-2.5 text-[11px] uppercase tracking-[0.2em] text-text-secondary">
                <span className="h-px w-5 bg-accent" />
                Recent projects
              </p>
              <Link
                href="/projects"
                className="group/va inline-flex items-center gap-2 font-display text-[13px] text-accent transition-all"
              >
                <span>View all</span>
                <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover/va:translate-x-1" />
              </Link>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {projects.slice(0, 5).map((project, i) => (
                <Link
                  key={project.id}
                  href={`/projects/${project.id}`}
                  className="group flex flex-col overflow-hidden rounded-card border border-border bg-surface transition-all duration-[400ms] ease-[cubic-bezier(.16,1,.3,1)] hover:-translate-y-1.5 hover:border-accent-dim hover:shadow-card-hover"
                >
                  {/* Thumbnail */}
                  <div
                    className="relative flex aspect-[16/10] items-center justify-center border-b border-border"
                    style={{ background: THUMB_GRADIENTS[i % THUMB_GRADIENTS.length] }}
                  >
                    <Video className="h-[34px] w-[34px] text-text-muted opacity-70 transition-all duration-300 group-hover:text-accent group-hover:opacity-100" />
                    <span className="absolute right-3 top-3 rounded-[5px] border border-border bg-background/65 px-2 py-1 text-[10.5px] tabular-nums tracking-wide text-text-secondary backdrop-blur-sm">
                      {project.aspect_ratio}
                    </span>
                    <div className="absolute left-1/2 top-1/2 flex h-[46px] w-[46px] -translate-x-1/2 -translate-y-1/2 scale-[.85] items-center justify-center rounded-full border border-accent text-accent opacity-0 transition-all duration-300 group-hover:scale-100 group-hover:opacity-100">
                      <Play className="h-3.5 w-3.5 fill-current" />
                    </div>
                  </div>

                  {/* Body */}
                  <div className="flex flex-1 flex-col p-[18px]">
                    <h3 className="mb-2 truncate font-display text-base font-medium tracking-tight transition-colors group-hover:text-accent">
                      {project.title}
                    </h3>
                    <p className="line-clamp-2 min-h-[40px] text-[13px] leading-relaxed text-text-secondary">
                      {project.script}
                    </p>

                    {/* Footer */}
                    <div className="mt-4 flex items-center justify-between gap-2.5 border-t border-border pt-3.5 text-[11.5px] tabular-nums text-text-muted">
                      <span className="flex items-center gap-1.5">
                        <Clock className="h-3 w-3 opacity-75" />
                        {project.duration}s
                      </span>
                      <span className="capitalize text-text-secondary">{project.style}</span>
                      <span className="flex items-center gap-1.5">
                        <Calendar className="h-3 w-3 opacity-75" />
                        {formatDate(project.created_at)}
                      </span>
                    </div>
                  </div>
                </Link>
              ))}

              {/* Create-new tile — always reachable inline. Stays visually "empty":
                  no lift, no shadow, just a border + wash shift on hover. */}
              <Link
                href="/generate"
                className="group flex min-h-full flex-col items-center justify-center gap-3.5 rounded-card border border-dashed border-border p-6 text-center transition-colors duration-300 hover:border-accent hover:bg-accent/[.04]"
              >
                <span className="flex h-11 w-11 items-center justify-center rounded-full border border-border text-text-secondary transition-colors duration-300 group-hover:border-accent group-hover:text-accent">
                  <Plus className="h-[18px] w-[18px]" />
                </span>
                <span className="font-display text-sm text-text-secondary transition-colors group-hover:text-text-primary">
                  New video
                </span>
                <span className="text-xs text-text-muted">Start a fresh generation</span>
              </Link>
            </div>
          </div>
        )}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
