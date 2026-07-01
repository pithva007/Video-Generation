"use client";

import React from "react";
import { Job, JobStatusType } from "../../types/api";
import { Check, X, AlertCircle } from "lucide-react";

interface JobStatusStepperProps {
  job: Job;
}

const PIPELINE_STAGES = [
  { status: "created", label: "Job Created" },
  { status: "queued", label: "In Queue" },
  { status: "researching", label: "Researching Subject Matter" },
  { status: "research_complete", label: "Subject Research Completed" },
  { status: "planning", label: "Planning Scenes & Prompts" },
  { status: "planning_complete", label: "Scene Breakdown Verified" },
  { status: "generating_assets", label: "Synthesizing AI Video & Audio" },
  { status: "assets_complete", label: "All Assets Completed" },
  { status: "rendering", label: "FFmpeg Rendering & Subtitles" },
  { status: "completed", label: "Video Ready" }
] as const;

export function JobStatusStepper({ job }: JobStatusStepperProps) {
  // Determine active stage index
  const getStageIndex = (status: JobStatusType): number => {
    if (status === "failed") {
      // Find the index of the failed stage
      const failStageMapping: Record<string, string> = {
        "research": "researching",
        "planning": "planning",
        "generating_assets": "generating_assets",
        "rendering": "rendering"
      };
      const matched = failStageMapping[job.failure_stage || ""] || "created";
      return PIPELINE_STAGES.findIndex(s => s.status === matched);
    }
    return PIPELINE_STAGES.findIndex(s => s.status === status);
  };

  const activeIndex = getStageIndex(job.status);

  return (
    <div className="rounded-lg border border-border bg-surface p-6">
      <h3 className="text-sm font-semibold uppercase tracking-wider text-text-secondary mb-6 border-b border-border pb-3">
        Pipeline Timeline
      </h3>

      <div className="flow-root">
        <ul className="-mb-8">
          {PIPELINE_STAGES.map((stage, stageIdx) => {
            const isCompleted = job.status !== "failed" ? stageIdx < activeIndex : stageIdx < activeIndex;
            const isActive = job.status !== "failed" && stageIdx === activeIndex;
            const isFailed = job.status === "failed" && stageIdx === activeIndex;
            const isPending = stageIdx > activeIndex;

            return (
              <li key={stage.status}>
                <div className="relative pb-8">
                  {/* Vertical connecting line */}
                  {stageIdx !== PIPELINE_STAGES.length - 1 ? (
                    <span
                      className={`absolute left-4 top-4 -ml-px h-full w-0.5 ${
                        isCompleted ? "bg-success" : "bg-border"
                      }`}
                      aria-hidden="true"
                    />
                  ) : null}

                  <div className="relative flex space-x-3 items-start">
                    {/* Node Icon Indicator */}
                    <div>
                      {isCompleted && (
                        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-success/15 border border-success/30 text-success">
                          <Check className="h-4 w-4" />
                        </span>
                      )}
                      {isActive && (
                        <span className="relative flex h-8 w-8 items-center justify-center rounded-full bg-accent/20 border border-accent">
                          <span className="absolute inline-flex h-full w-full rounded-full bg-accent/30 animate-ping opacity-75" />
                          <span className="h-2 w-2 rounded-full bg-accent" />
                        </span>
                      )}
                      {isFailed && (
                        <span className="flex h-8 w-8 items-center justify-center rounded-full bg-error/15 border border-error/30 text-error">
                          <X className="h-4 w-4" />
                        </span>
                      )}
                      {isPending && (
                        <span className="flex h-8 w-8 items-center justify-center rounded-full border border-border bg-surface-raised text-text-muted">
                          <span className="h-1.5 w-1.5 rounded-full bg-text-muted" />
                        </span>
                      )}
                    </div>

                    {/* Node Text Detail */}
                    <div className="min-w-0 flex-1 pt-1.5 flex justify-between space-x-4">
                      <div>
                        <p
                          className={`text-xs font-semibold ${
                            isActive
                              ? "text-accent"
                              : isFailed
                              ? "text-error"
                              : isCompleted
                              ? "text-text-primary"
                              : "text-text-secondary"
                          }`}
                        >
                          {stage.label}
                        </p>
                        
                        {/* Inline failure details for failed stage */}
                        {isFailed && (
                          <div className="mt-1 flex items-start gap-1 rounded bg-error/5 border border-error/10 p-2 text-[10px] text-error max-w-md">
                            <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                            <div className="break-all">
                              <span className="font-semibold uppercase tracking-wider text-[9px] block">Error Details:</span>
                              {job.failure_reason || "Task execution failed unexpectedly."}
                            </div>
                          </div>
                        )}
                      </div>
                      
                      <div className="whitespace-nowrap text-right text-[10px] text-text-muted">
                        {isCompleted && "Done"}
                        {isActive && "Active..."}
                        {isFailed && "Failed"}
                        {isPending && "Pending"}
                      </div>
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
