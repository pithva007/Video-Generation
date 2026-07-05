"use client";

import React, { useState } from "react";
import { useForm, Controller } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api-client";
import { useAuth } from "../../lib/auth";
import { useRouter } from "next/navigation";
import { Loader2, Monitor, Smartphone, Square, Sparkles, AlertCircle } from "lucide-react";

const generateFormSchema = z.object({
  title: z
    .string()
    .min(1, "Title is required.")
    .max(100, "Title cannot exceed 100 characters."),
  script: z
    .string()
    .min(50, "Script must be at least 50 characters.")
    .max(2000, "Script cannot exceed 2000 characters."),
  duration: z.number().refine(val => [15, 30, 60, 90].includes(val), {
    message: "Invalid duration.",
  }),
  aspect_ratio: z.enum(["16:9", "9:16", "1:1"]),
  style: z.string().min(1, "Style selection is required."),
});

type GenerateFields = z.infer<typeof generateFormSchema>;

const DURATION_OPTIONS = [15, 30, 60, 90];

const ASPECT_RATIO_OPTIONS = [
  { value: "16:9", label: "16:9 Landscape", icon: Monitor },
  { value: "9:16", label: "9:16 Vertical", icon: Smartphone },
  { value: "1:1", label: "1:1 Square", icon: Square },
] as const;

const STYLE_OPTIONS = ["Cinematic", "Documentary", "Commercial", "Dynamic"];

export function GenerateForm() {
  const router = useRouter();
  const { activeWorkspace, isLoading: isAuthLoading } = useAuth();
  const [error, setError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    control,
    watch,
    formState: { errors, isSubmitting },
  } = useForm<GenerateFields>({
    resolver: zodResolver(generateFormSchema),
    defaultValues: {
      title: "",
      script: "",
      duration: 30,
      aspect_ratio: "9:16",
      style: "Cinematic",
    },
  });

  const titleValue = watch("title") || "";
  const scriptValue = watch("script") || "";

  const onSubmit = async (data: GenerateFields) => {
    setError(null);
    if (!activeWorkspace) {
      setError("Your workspace is still loading — try again in a moment.");
      return;
    }
    try {
      // 1. Create project
      const project = await api.projects.create({
        title: data.title,
        script: data.script,
        duration: Number(data.duration),
        aspect_ratio: data.aspect_ratio,
        style: data.style.toLowerCase(),
      });

      // 2. Trigger Celery Job
      const job = await api.jobs.create({ project_id: project.id });

      // 3. Redirect immediately to the job progress page
      router.push(`/jobs/${job.id}`);
    } catch (err: any) {
      setError(err.message || "Failed to initiate video generation. Please verify your workspace.");
    }
  };

  return (
    <div className="mx-auto max-w-[680px] bg-surface rounded-lg border border-border p-6 sm:p-8 shadow-xl">
      <div className="flex items-center gap-3 border-b border-border pb-6 mb-6">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-white">
          <Sparkles className="h-5 w-5" />
        </div>
        <div>
          <h1 className="text-xl font-bold text-text-primary">Create New Video</h1>
          <p className="text-xs text-text-secondary mt-0.5">Let StudioAI script and compile assets for you</p>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded bg-error/10 border border-error/20 p-3 text-xs text-error mb-6">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        {/* Title Field */}
        <div>
          <div className="flex justify-between items-center mb-1.5">
            <label className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
              Video Title
            </label>
            <span className="text-[10px] text-text-muted">{titleValue.length}/100</span>
          </div>
          <input
            type="text"
            placeholder="e.g. Dream11 Cricket Promotion"
            {...register("title")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.title ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.title && (
            <p className="text-xs text-error mt-1">{errors.title.message}</p>
          )}
        </div>

        {/* Script Field */}
        <div>
          <div className="flex justify-between items-center mb-1.5">
            <label className="text-xs font-semibold uppercase tracking-wider text-text-secondary">
              Video Script
            </label>
            <span className="text-[10px] text-text-muted">{scriptValue.length}/2000</span>
          </div>
          <textarea
            placeholder="Write a clear script describing your video timeline. Minimum 50 characters."
            rows={6}
            {...register("script")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary font-mono outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.script ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.script && (
            <p className="text-xs text-error mt-1">{errors.script.message}</p>
          )}
        </div>

        {/* Duration segmented control */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-text-secondary mb-2">
            Target Duration
          </label>
          <Controller
            name="duration"
            control={control}
            render={({ field }) => (
              <div className="flex rounded-md border border-border bg-surface-raised p-1 gap-1">
                {DURATION_OPTIONS.map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => field.onChange(opt)}
                    className={`flex-1 rounded py-1.5 text-xs font-medium transition-all ${
                      field.value === opt
                        ? "bg-accent text-white shadow-sm"
                        : "text-text-secondary hover:text-text-primary hover:bg-surface"
                    }`}
                  >
                    {opt}s
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        {/* Aspect Ratio segmented selector */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-text-secondary mb-2">
            Aspect Ratio
          </label>
          <Controller
            name="aspect_ratio"
            control={control}
            render={({ field }) => (
              <div className="grid grid-cols-3 gap-3">
                {ASPECT_RATIO_OPTIONS.map((opt) => {
                  const Icon = opt.icon;
                  const isSelected = field.value === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => field.onChange(opt.value)}
                      className={`flex flex-col items-center gap-2 rounded-lg border p-3 text-center transition-all ${
                        isSelected
                          ? "border-accent bg-accent/5 text-accent"
                          : "border-border bg-surface-raised text-text-secondary hover:text-text-primary hover:bg-surface"
                      }`}
                    >
                      <Icon className="h-5 w-5" />
                      <span className="text-xs font-medium">{opt.label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          />
        </div>

        {/* Style pills selector */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-text-secondary mb-2">
            Visual Style
          </label>
          <Controller
            name="style"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {STYLE_OPTIONS.map((opt) => {
                  const isSelected = field.value === opt;
                  return (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => field.onChange(opt)}
                      className={`rounded-full px-4 py-1.5 text-xs font-semibold border transition-all ${
                        isSelected
                          ? "border-accent bg-accent text-white"
                          : "border-border bg-surface-raised text-text-secondary hover:text-text-primary hover:bg-surface"
                      }`}
                    >
                      {opt}
                    </button>
                  );
                })}
              </div>
            )}
          />
        </div>

        {/* Submit button */}
        <button
          type="submit"
          disabled={isSubmitting || isAuthLoading || !activeWorkspace}
          className="flex w-full items-center justify-center rounded-md bg-accent py-3 text-sm font-semibold text-white transition-colors hover:bg-accent-hover focus:outline-none disabled:opacity-50 mt-8"
        >
          {isSubmitting || isAuthLoading ? (
            <Loader2 className="h-4 w-4 animate-spin mr-2" />
          ) : null}
          <span>{isAuthLoading ? "Loading workspace…" : "Generate Video →"}</span>
        </button>
      </form>
    </div>
  );
}
