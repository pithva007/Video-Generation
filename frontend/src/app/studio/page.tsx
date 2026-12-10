"use client";

import React from "react";
import { PageWrapper } from "../../components/layout/PageWrapper";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api-client";
import { useAuth } from "../../lib/auth";
import Link from "next/link";
import { Plus, Calendar, Clock, ArrowRight, Loader2, Play } from "lucide-react";

// Each tile's metadata strip is colour-coded back to a SMPTE bar,
// echoing the design's format→colour system.
const BAR_COLORS = ["#E0C400", "#00BFC8", "#00B050", "#C4009B", "#3D4FE6", "#D42A1E"];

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
    <PageWrapper requireAuth={false}>
      <div className="space-y-10">
        {/* Hero band */}
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-6 border-b border-border pb-9">
          <div>
            <span className="eyebrow block mb-3">Production Dashboard</span>
            <h1 className="h-display text-[clamp(38px,7vw,64px)]">
              Welcome back,{" "}
              <span className="text-accent">{user?.email.split("@")[0]}</span>
            </h1>
            <p className="mt-3 text-[14.5px] text-text-secondary max-w-[52ch]">
              Select an existing video or start a new generation below.
            </p>
          </div>

          <Link
            href="/generate"
            className="inline-flex items-center justify-center gap-2.5 rounded-card bg-accent px-6 pt-3 pb-2.5 font-display text-[19px] font-extrabold uppercase tracking-[.02em] text-accent-ink transition-all hover:brightness-110 hover:-translate-y-px"
          >
            <Plus className="h-4 w-4" strokeWidth={3} />
            <span>New Video</span>
          </Link>
        </div>

        {/* Content Body */}
        {isLoading ? (
          <div className="flex h-64 items-center justify-center">
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-accent" />
              <span className="font-mono text-[10px] uppercase tracking-[.1em] text-text-secondary">Loading workspace…</span>
            </div>
          </div>
        ) : !projects || projects.length === 0 ? (
          /* Empty State */
          <div className="flex flex-col items-center justify-center rounded-card border border-dashed border-border bg-surface p-12 text-center max-w-2xl mx-auto mt-8">
            <span className="smpte-bars h-2 w-40 rounded-[2px] mb-6" aria-hidden="true">
              <i /><i /><i /><i /><i /><i /><i />
            </span>
            <h3 className="h-display text-2xl">Create your first video</h3>
            <p className="text-xs text-text-secondary mt-2 max-w-sm">
              Provide a title, complete narrative script, and custom aspects to begin composing professional short-form videos automatically.
            </p>
            <Link
              href="/generate"
              className="mt-7 inline-flex items-center gap-2 rounded-card bg-accent px-5 pt-2.5 pb-2 font-display text-[16px] font-extrabold uppercase text-accent-ink transition-all hover:brightness-110"
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={3} />
              <span>Create Video</span>
            </Link>
          </div>
        ) : (
          /* Recent Projects Grid */
          <div className="space-y-7">
            <div className="flex items-center justify-between">
              <span className="eyebrow flex items-center gap-2.5">
                <span className="h-px w-5 bg-accent" />
                Recent projects
              </span>
              <Link
                href="/projects"
                className="group/va inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[.08em] text-accent transition-all"
              >
                <span>View all</span>
                <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover/va:translate-x-1" />
              </Link>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {projects.slice(0, 5).map((project, i) => (
                <Link
                  key={project.id}
                  href={`/projects/${project.id}`}
                  className="group flex flex-col overflow-hidden rounded-card border border-border bg-surface transition-all duration-200 hover:-translate-y-1 hover:border-surface-raised hover:shadow-card-hover"
                >
                  {/* Placeholder frame: faint colour bars + timecode strip */}
                  <div className="relative aspect-[16/10] overflow-hidden bg-bg-alt leader-sweep">
                    <span className="smpte-bars absolute inset-0 opacity-[.38]" aria-hidden="true">
                      <i /><i /><i /><i /><i /><i /><i />
                    </span>
                    <span className="absolute left-2 top-2 rounded-[2px] bg-bg-alt/70 px-1.5 py-0.5 font-mono text-[8px] tracking-[.06em] text-text-primary">
                      {project.aspect_ratio}
                    </span>
                    <div className="absolute inset-x-0 bottom-0 flex justify-between bg-bg-alt/[.78] px-2 py-1 font-mono text-[8px] tracking-[.06em] text-text-secondary">
                      <span className="rec-dot">REC</span>
                      <span>{String(project.duration).padStart(2, "0")}:00:00</span>
                    </div>
                    <div className="absolute left-1/2 top-1/2 flex h-[44px] w-[44px] -translate-x-1/2 -translate-y-1/2 scale-[.85] items-center justify-center rounded-full bg-bg-alt/70 text-text-primary opacity-0 backdrop-blur-sm transition-all duration-200 group-hover:scale-100 group-hover:opacity-100">
                      <Play className="h-3.5 w-3.5 fill-current" />
                    </div>
                  </div>

                  {/* Metadata strip — colour-coded to its bar */}
                  <div
                    className="flex flex-1 flex-col p-4"
                    style={{ borderTop: `2px solid ${BAR_COLORS[i % BAR_COLORS.length]}` }}
                  >
                    <h3 className="mb-1.5 truncate text-[14px] font-semibold leading-tight transition-colors group-hover:text-accent">
                      {project.title}
                    </h3>
                    <p className="line-clamp-2 min-h-[36px] font-mono text-[10px] leading-[1.6] text-text-muted tracking-[.02em]">
                      {project.script}
                    </p>

                    {/* Footer */}
                    <div className="mt-4 flex items-center justify-between gap-2.5 border-t border-border pt-3 font-mono text-[9px] tracking-[.05em] text-text-muted uppercase">
                      <span className="flex items-center gap-1.5">
                        <Clock className="h-3 w-3 opacity-75" />
                        {project.duration}s
                      </span>
                      <span>{project.style}</span>
                      <span className="flex items-center gap-1.5">
                        <Calendar className="h-3 w-3 opacity-75" />
                        {formatDate(project.created_at)}
                      </span>
                    </div>
                  </div>
                </Link>
              ))}

              {/* Create-new tile */}
              <Link
                href="/generate"
                className="group flex min-h-full flex-col items-center justify-center gap-3.5 rounded-card border border-dashed border-border p-6 text-center transition-colors duration-200 hover:border-accent hover:bg-accent/[.04]"
              >
                <span className="flex h-11 w-11 items-center justify-center rounded-full border border-border text-text-secondary transition-colors duration-200 group-hover:border-accent group-hover:text-accent">
                  <Plus className="h-[18px] w-[18px]" />
                </span>
                <span className="font-display text-lg font-bold uppercase text-text-secondary transition-colors group-hover:text-text-primary">
                  New video
                </span>
                <span className="font-mono text-[9px] uppercase tracking-[.1em] text-text-muted">Start a fresh generation</span>
              </Link>
            </div>
          </div>
        )}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
