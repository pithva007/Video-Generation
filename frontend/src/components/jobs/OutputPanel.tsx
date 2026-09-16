"use client";

import React, { useEffect, useState } from "react";
import { Job } from "../../types/api";
import { api } from "../../lib/api-client";
import { Play, Download, AlertTriangle, RefreshCw, FileText, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";

interface OutputPanelProps {
  job: Job;
}

export function OutputPanel({ job }: OutputPanelProps) {
  const router = useRouter();
  const [isRetrying, setIsRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [output, setOutput] = useState<{
    video_url: string;
    subtitle_url?: string | null;
  } | null>(null);
  const [outputError, setOutputError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    if (job.status !== "completed") {
      setOutput(null);
      setOutputError(null);
      return () => {
        active = false;
      };
    }

    api.jobs.getOutput(job.id)
      .then((result) => {
        if (active) setOutput(result);
      })
      .catch((error: Error) => {
        if (active) setOutputError(error.message || "Could not load the rendered output.");
      });

    return () => {
      active = false;
    };
  }, [job.id, job.status]);

  const handleTryAgain = async () => {
    setIsRetrying(true);
    setRetryError(null);
    try {
      // Re-trigger job using same project ID
      const newJob = await api.jobs.create({ project_id: job.project_id });
      router.push(`/jobs/${newJob.id}`);
    } catch (err: any) {
      setRetryError(err.message || "Failed to trigger retry job.");
      setIsRetrying(false);
    }
  };

  // 1. Loading / In Progress State
  if (job.status !== "completed" && job.status !== "failed") {
    return (
      <div className="flex flex-col items-center justify-center rounded-card border border-border bg-surface p-8 h-96 text-center">
        <div className="relative w-full h-48 rounded bg-gradient-to-r from-surface-raised via-surface to-surface-raised animate-pulse flex items-center justify-center mb-6 overflow-hidden border border-border/50">
          <div className="absolute inset-0 bg-gradient-to-r from-accent/5 via-transparent to-accent/5 animate-shimmer" />
          <Loader2 className="h-8 w-8 animate-spin text-accent" />
        </div>
        <h4 className="text-sm font-semibold text-text-primary capitalize">
          Stage: {job.status.replace("_", " ")}
        </h4>
        <p className="text-xs text-text-secondary mt-1.5 max-w-sm">
          Please wait while ShoAI processes your request. The video player will load automatically when finished.
        </p>
      </div>
    );
  }

  // 2. Failed State
  if (job.status === "failed") {
    return (
      <div className="rounded-card border border-error/20 bg-error/5 p-6 flex flex-col items-center text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-error/15 text-error mb-4 border border-error/35">
          <AlertTriangle className="h-6 w-6" />
        </div>
        <h3 className="text-sm font-bold text-text-primary">Generation Pipeline Failed</h3>
        <p className="text-xs text-text-secondary mt-2 max-w-md">
          {job.failure_reason || "The job pipeline encountered an unrecoverable failure during composition."}
        </p>

        {retryError && (
          <p className="text-xs text-error mt-2 font-medium">{retryError}</p>
        )}

        <button
          onClick={handleTryAgain}
          disabled={isRetrying}
          className="mt-6 flex items-center gap-2 rounded-card bg-accent px-4 pt-2 pb-1.5 font-display text-[15px] font-extrabold uppercase text-accent-ink transition-all hover:brightness-110 disabled:opacity-50"
        >
          {isRetrying ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          <span>Try Again</span>
        </button>
      </div>
    );
  }

  // 3. Completed state: HTML5 video player + downloads
  if (!output) {
    return (
      <div className="rounded-card border border-border bg-surface p-6 text-center">
        <Loader2 className="mx-auto h-6 w-6 animate-spin text-accent" />
        <p className="mt-3 text-sm text-text-secondary">
          {outputError || "Preparing your secure video link..."}
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-card border border-border bg-surface p-6 space-y-6">
      <h3 className="eyebrow border-b border-border pb-3">Render Result</h3>

      {/* Video Player */}
      <div className="relative rounded overflow-hidden bg-black aspect-video border border-border/50">
        <video 
          src={output.video_url}
          controls
          className="w-full h-full object-contain"
          preload="metadata"
        >
          {output.subtitle_url && (
            <track 
              kind="subtitles"
              src={output.subtitle_url}
              srcLang="en"
              label="English subtitles"
              default
            />
          )}
          Your browser does not support the video tag.
        </video>
      </div>

      {/* Action CTA Buttons */}
      <div className="flex flex-col sm:flex-row gap-3 pt-2">
        <a
          href={output.video_url}
          download="final.mp4"
          className="flex-1 flex items-center justify-center gap-2 rounded-card bg-accent pt-2.5 pb-2 font-display text-[15px] font-extrabold uppercase text-accent-ink transition-all hover:brightness-110"
        >
          <Download className="h-4 w-4" />
          <span>Download Video (MP4)</span>
        </a>
        
        {output.subtitle_url && (
          <a
            href={output.subtitle_url}
            download="subtitles.srt"
            className="flex items-center justify-center gap-2 rounded-chip border border-border bg-surface-raised px-4 py-2.5 text-xs font-semibold text-text-secondary transition-colors hover:text-text-primary hover:bg-surface"
          >
            <FileText className="h-4 w-4" />
            <span>Subtitles (SRT)</span>
          </a>
        )}
      </div>
    </div>
  );
}
