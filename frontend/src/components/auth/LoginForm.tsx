"use client";

import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "../../lib/auth";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Loader2, Video, AlertCircle } from "lucide-react";

const loginSchema = z.object({
  email: z.string().email("Please enter a valid email address."),
  password: z.string().min(6, "Password must be at least 6 characters."),
});

type LoginFields = z.infer<typeof loginSchema>;

export function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [error, setError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginFields>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (data: LoginFields) => {
    setError(null);
    try {
      await login(data.email, data.password);
      const redirectUrl = searchParams.get("redirect") || "/studio";
      router.push(redirectUrl);
    } catch (err: any) {
      setError(err.message || "Failed to log in. Please check your credentials.");
    }
  };

  return (
    <div className="w-full max-w-md rounded-lg border border-border bg-surface p-8 shadow-xl">
      <div className="flex flex-col items-center mb-8">
        <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-accent text-white mb-3">
          <Video className="h-6 w-6" />
        </div>
        <h2 className="text-2xl font-bold tracking-tight text-text-primary">Sign in to StudioAI</h2>
        <p className="text-sm text-text-secondary mt-1">Enter your details to manage your projects</p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded bg-error/10 border border-error/20 p-3 text-xs text-error mb-6">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-text-secondary mb-1.5">
            Email Address
          </label>
          <input
            type="email"
            placeholder="name@company.com"
            {...register("email")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.email ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.email && (
            <p className="text-xs text-error mt-1">{errors.email.message}</p>
          )}
        </div>

        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-text-secondary mb-1.5">
            Password
          </label>
          <input
            type="password"
            placeholder="••••••••"
            {...register("password")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.password ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.password && (
            <p className="text-xs text-error mt-1">{errors.password.message}</p>
          )}
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          className="flex w-full items-center justify-center rounded-md bg-accent py-2 text-sm font-semibold text-white transition-colors hover:bg-accent-hover focus:outline-none disabled:opacity-50"
        >
          {isSubmitting ? (
            <Loader2 className="h-4 w-4 animate-spin mr-2" />
          ) : null}
          <span>Sign In</span>
        </button>
      </form>

      <div className="text-center mt-6 text-xs text-text-secondary">
        Don&apos;t have an account?{" "}
        <Link href="/register" className="text-accent hover:underline font-medium">
          Create account
        </Link>
      </div>
    </div>
  );
}
