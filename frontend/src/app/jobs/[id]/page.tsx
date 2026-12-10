"use client";

import React from "react";
import { useParams } from "next/navigation";
import { PageWrapper } from "../../../components/layout/PageWrapper";
import { JobStatusStepper } from "../../../components/jobs/JobStatusStepper";
import { OutputPanel } from "../../../components/jobs/OutputPanel";
import { useJobPolling } from "../../../hooks/use-job-polling";
import { Loader2, Film, ArrowLeft } from "lucide-react";
import Link from "next/link";

export default function JobDetailPage() {
  const params = useParams();
  const jobId = params.id as string;
  const { data: job, isLoading, error } = useJobPolling(jobId);

  return (
    <PageWrapper requireAuth={false}>
      <div className="space-y-6">
        {/* Top Breadcrumb Header */}
        <div className="flex items-center justify-between border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <Link
              href="/studio"
              className="flex h-8 w-8 items-center justify-center rounded-chip border border-border bg-surface text-text-secondary hover:text-text-primary hover:bg-surface-raised transition-colors"
              title="Back to Dashboard"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="flex items-center gap-2">
              <Film className="h-5 w-5 text-accent animate-pulse" />
              <div>
                <h1 className="h-display text-2xl text-text-primary">Generation Pipeline</h1>
                <p className="text-[10px] text-text-muted font-mono tracking-tight">Job ID: {jobId}</p>
              </div>
            </div>
          </div>

          {job && (
            <div className="flex items-center gap-1.5 rounded-full bg-surface-raised border border-border px-3 py-1 text-xs">
              <span className="text-[10px] text-text-secondary uppercase font-semibold">Status:</span>
              <span className={`font-semibold capitalize ${
                job.status === "completed" 
                  ? "text-success" 
                  : job.status === "failed" 
                  ? "text-error" 
                  : "text-accent"
              }`}>
                {job.status.replace("_", " ")}
              </span>
            </div>
          )}
        </div>

        {/* Content Body */}
        {isLoading && (
          <div className="flex h-64 items-center justify-center">
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-accent" />
              <span className="text-xs text-text-secondary">Connecting to pipeline...</span>
            </div>
          </div>
        )}

        {error && (
          <div className="rounded-card border border-error/20 bg-error/5 p-6 text-center text-xs text-error">
            Failed to connect to video generation task. Please verify your connection to the FastAPI server.
          </div>
        )}

        {job && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
            {/* Left column: Timeline steppers */}
            <div className="lg:col-span-5">
              <JobStatusStepper job={job} />
            </div>

            {/* Right column: Output Video player */}
            <div className="lg:col-span-7">
              <OutputPanel job={job} />
            </div>
          </div>
        )}
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
