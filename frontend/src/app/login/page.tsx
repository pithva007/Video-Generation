"use client";

import React from "react";
import { LoginForm } from "../../components/auth/LoginForm";
import { WaitlistForm } from "../../components/auth/WaitlistForm";
import { PageWrapper } from "../../components/layout/PageWrapper";

// On deployments without a backend (e.g. the Vercel marketing deploy),
// the auth card becomes a waitlist signup instead.
const WAITLIST_MODE = process.env.NEXT_PUBLIC_WAITLIST_MODE === "true";

// The seven-bar service menu from the design — here it names the pipeline.
const PIPELINE_BARS = [
  { label: "Script", color: "#D9DCE1" },
  { label: "Research", color: "#E0C400" },
  { label: "Scenes", color: "#00BFC8" },
  { label: "Footage", color: "#00B050" },
  { label: "Voice", color: "#C4009B" },
  { label: "Render", color: "#D42A1E" },
  { label: "Publish", color: "#3D4FE6" },
] as const;

export default function LoginPage() {
  return (
    <PageWrapper requireAuth={false}>
      <div className="grid min-h-[80vh] items-center gap-12 lg:grid-cols-[1.2fr_1fr]">
        {/* Hero — straight from the design's landing treatment */}
        <div>
          <span className="eyebrow block mb-4">
            AI Video Production Studio
          </span>
          <h1 className="h-display font-black text-[clamp(52px,9vw,120px)] leading-[.86] tracking-[-.01em] mb-6">
            <span className="block">Videos in</span>
            <span className="block font-normal text-text-secondary">minutes,</span>
            <span className="block">not months.</span>
          </h1>
          <p className="text-[clamp(15px,2vw,18px)] text-text-secondary max-w-[46ch] mb-9">
            Give ShoAI a title and a script. It researches, plans scenes,
            sources licensed footage, voices the narration and renders a
            finished vertical video — automatically.
          </p>

          {/* Seven-bar pipeline menu */}
          <div className="hidden sm:grid grid-cols-7 gap-0.5 h-[clamp(90px,14vw,150px)] rounded-card overflow-hidden">
            {PIPELINE_BARS.map((bar, i) => (
              <div
                key={bar.label}
                className="relative overflow-hidden origin-top animate-none motion-safe:[animation:wipe_.5s_cubic-bezier(.2,.7,.3,1)_both]"
                style={{ background: bar.color, animationDelay: `${0.05 + i * 0.06}s` }}
              >
                <span className="absolute inset-x-0 bottom-0 h-[70%] bg-gradient-to-t from-bg-alt/80 to-transparent" />
                <span
                  className="absolute bottom-2.5 left-1/2 -translate-x-1/2 rotate-180 font-mono text-[clamp(8px,1vw,10px)] font-semibold uppercase tracking-[.11em] text-text-primary whitespace-nowrap"
                  style={{ writingMode: "vertical-rl" }}
                >
                  {bar.label}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Sign-in card — or the waitlist, on marketing-only deploys */}
        <div className="flex justify-center lg:justify-end">
          {WAITLIST_MODE ? <WaitlistForm /> : <LoginForm />}
        </div>
      </div>
    </PageWrapper>
  );
}
export const dynamic = "force-dynamic";
