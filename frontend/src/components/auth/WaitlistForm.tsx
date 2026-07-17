"use client";

import React, { useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Loader2, AlertCircle, Check } from "lucide-react";

const waitlistSchema = z.object({
  name: z.string().min(2, "Please enter your name.").max(100),
  phone: z
    .string()
    .regex(/^[+().\-\s\d]{7,25}$/, "Please enter a valid phone number."),
  email: z.string().email("Please enter a valid email address."),
  // NOTE: the honeypot is intentionally NOT part of this schema. Password
  // managers / browser autofill routinely populate an off-screen field, and a
  // schema rule on it would fail validation with no visible error — silently
  // killing the submit for real users. It's read via a ref and checked
  // server-side instead (see the hidden input below).
});

type WaitlistFields = z.infer<typeof waitlistSchema>;

export function WaitlistForm() {
  const [error, setError] = useState<string | null>(null);
  const [position, setPosition] = useState<number | null>(null);
  const [isDone, setIsDone] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<WaitlistFields>({
    resolver: zodResolver(waitlistSchema),
  });

  // Honeypot value lives outside react-hook-form so it can never block a submit.
  const honeypotRef = useRef<HTMLInputElement>(null);

  const onSubmit = async (data: WaitlistFields) => {
    setError(null);
    try {
      const res = await fetch("/api/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...data, hp: honeypotRef.current?.value ?? "" }),
      });
      const payload = await res.json();
      if (!res.ok) {
        throw new Error(payload.error || "Something went wrong. Please try again.");
      }
      setPosition(payload.position ?? null);
      setIsDone(true);
    } catch (err: any) {
      setError(err.message || "Something went wrong. Please try again.");
    }
  };

  if (isDone) {
    return (
      <div className="w-full max-w-md rounded-card border border-border bg-surface p-8 text-center">
        <span className="smpte-bars h-2.5 w-32 rounded-[2px] mb-6 mx-auto flex" aria-hidden="true">
          <i /><i /><i /><i /><i /><i /><i />
        </span>
        <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-accent text-accent-ink">
          <Check className="h-6 w-6" strokeWidth={3} />
        </div>
        <h2 className="h-display text-3xl text-text-primary">You&apos;re on the list</h2>
        <p className="font-mono text-[10px] uppercase tracking-[.1em] text-text-muted mt-3 leading-relaxed">
          {position ? (
            <>Signup #{position} logged.<br />We&apos;ll reach out when your studio seat opens.</>
          ) : (
            <>Signup logged.<br />We&apos;ll reach out when your studio seat opens.</>
          )}
        </p>
      </div>
    );
  }

  return (
    <div className="w-full max-w-md rounded-card border border-border bg-surface p-8">
      <div className="flex flex-col items-center mb-8">
        <span className="smpte-bars h-2.5 w-32 rounded-[2px] mb-5 flex" aria-hidden="true">
          <i /><i /><i /><i /><i /><i /><i />
        </span>
        <h2 className="h-display text-3xl text-text-primary">Join the waitlist</h2>
        <p className="font-mono text-[10px] uppercase tracking-[.1em] text-text-muted mt-2.5 text-center">
          Early access is rolling out in batches
        </p>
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
            Full Name
          </label>
          <input
            type="text"
            placeholder="Your name"
            autoComplete="name"
            {...register("name")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.name ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.name && <p className="text-xs text-error mt-1">{errors.name.message}</p>}
        </div>

        <div>
          <label className="block font-mono text-[10px] font-normal uppercase tracking-[.13em] text-text-muted mb-1.5">
            Phone Number
          </label>
          <input
            type="tel"
            placeholder="+91 98765 43210"
            autoComplete="tel"
            {...register("phone")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.phone ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.phone && <p className="text-xs text-error mt-1">{errors.phone.message}</p>}
        </div>

        <div>
          <label className="block font-mono text-[10px] font-normal uppercase tracking-[.13em] text-text-muted mb-1.5">
            Email Address
          </label>
          <input
            type="email"
            placeholder="name@company.com"
            autoComplete="email"
            {...register("email")}
            className={`w-full rounded border bg-surface-raised px-3.5 py-2 text-sm text-text-primary outline-none transition-colors placeholder:text-text-muted focus:border-accent ${
              errors.email ? "border-error focus:border-error" : "border-border"
            }`}
          />
          {errors.email && <p className="text-xs text-error mt-1">{errors.email.message}</p>}
        </div>

        {/* Honeypot — hidden from humans, tempting to bots. Uses a non-semantic
            name ("hp_field") so browser autofill won't populate it, and is read
            via ref (not registered with react-hook-form) so it never affects
            validation. The server drops any submission where it is non-empty. */}
        <input
          type="text"
          name="hp_field"
          tabIndex={-1}
          autoComplete="off"
          aria-hidden="true"
          className="absolute left-[-9999px] h-0 w-0 opacity-0"
          ref={honeypotRef}
        />

        <button
          type="submit"
          disabled={isSubmitting}
          className="flex w-full items-center justify-center rounded-card bg-accent pt-2.5 pb-2 font-display text-[17px] font-extrabold uppercase tracking-[.02em] text-accent-ink transition-all hover:brightness-110 focus:outline-none disabled:opacity-50"
        >
          {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin mr-2" /> : null}
          <span>Join the Waitlist</span>
        </button>
      </form>

      <p className="text-center mt-6 font-mono text-[9px] uppercase tracking-[.08em] text-text-muted">
        No spam — one message when your seat is ready
      </p>
    </div>
  );
}
