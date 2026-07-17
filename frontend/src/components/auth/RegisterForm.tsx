"use client";

import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "../../lib/auth";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Loader2, Video, AlertCircle } from "lucide-react";

const registerSchema = z.object({
  email: z.string().email("Please enter a valid email address."),
  password: z.string().min(6, "Password must be at least 6 characters."),
  confirmPassword: z.string().min(6, "Confirm password must be at least 6 characters."),
}).refine((data) => data.password === data.confirmPassword, {
  message: "Passwords do not match.",
  path: ["confirmPassword"],
});

type RegisterFields = z.infer<typeof registerSchema>;

export function RegisterForm() {
  const { register: signup, login } = useAuth();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterFields>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (data: RegisterFields) => {
    setError(null);
    try {
      await signup(data.email, data.password);
      // Auto login user after successful registration
      await login(data.email, data.password);
      setSuccess(true);
      router.push("/");
    } catch (err: any) {
      setError(err.message || "Failed to create account. Email may already be in use.");
    }
  };

  return (
    <div className="w-full max-w-md rounded-card border border-border bg-surface p-8 ">
      <div className="flex flex-col items-center mb-8">
        <span className="smpte-bars h-2.5 w-32 rounded-[2px] mb-5 flex" aria-hidden="true">
          <i /><i /><i /><i /><i /><i /><i />
        </span>
        <h2 className="h-display text-3xl text-text-primary">Create an account</h2>
        <p className="text-sm text-text-secondary mt-1">Get started generating automated AI short-forms</p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded bg-error/10 border border-error/20 p-3 text-xs text-error mb-6">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
        <div>
          <label className="block font-mono text-[10px] font-normal uppercase tracking-[.13em] text-text-muted mb-1.5">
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
          <label className="block font-mono text-[10px] font-normal uppercase tracking-[.13em] text-text-muted mb-1.5">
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

        <div>
          <label className="block font-mono text-[10px] font-normal uppercase tracking-[.13em] text-text-muted mb-1.5">
            Confirm Password
          </label>
          <input
            type="password"
            placeholder="••••••••"
            {...register("confirmPassword")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.confirmPassword ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.confirmPassword && (
            <p className="text-xs text-error mt-1">{errors.confirmPassword.message}</p>
          )}
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          className="flex w-full items-center justify-center rounded-card bg-accent pt-2.5 pb-2 font-display text-[17px] font-extrabold uppercase tracking-[.02em] text-accent-ink transition-all hover:brightness-110 focus:outline-none disabled:opacity-50"
        >
          {isSubmitting ? (
            <Loader2 className="h-4 w-4 animate-spin mr-2" />
          ) : null}
          <span>Sign Up</span>
        </button>
      </form>

      <div className="text-center mt-6 text-xs text-text-secondary">
        Already have an account?{" "}
        <Link href="/login" className="text-accent hover:underline font-medium">
          Sign in
        </Link>
      </div>
    </div>
  );
}
