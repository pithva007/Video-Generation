"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "../../lib/auth";
import { ChevronDown, LogOut, Settings, Plus } from "lucide-react";

export function Header() {
  const { user, workspaces, activeWorkspace, switchWorkspace, logout } = useAuth();
  const pathname = usePathname();
  const [isWorkspaceOpen, setIsWorkspaceOpen] = useState(false);
  const [isUserOpen, setIsUserOpen] = useState(false);

  if (!user) return null;

  const tabs = [
    { href: "/studio", label: "Dashboard" },
    { href: "/projects", label: "Projects" },
    { href: "/settings", label: "Settings" },
  ];

  return (
    <header className="sticky top-0 z-50 border-b border-border bg-background/[.82] backdrop-blur-md">
      <div className="mx-auto flex h-[60px] max-w-[1360px] items-center justify-between px-5 sm:px-6 lg:px-12">
        {/* Left: Logo and Main Nav */}
        <div className="flex items-center gap-10">
          <Link href="/studio" className="flex items-center gap-2.5">
            {/* SMPTE colour-bar mark */}
            <span className="smpte-bars h-5 w-[22px] flex-none rounded-[1px]" aria-hidden="true">
              <i /><i /><i /><i /><i /><i /><i />
            </span>
            <span className="font-display text-[21px] font-black uppercase tracking-[.01em] whitespace-nowrap leading-none pt-0.5">
              Studio<span className="text-accent">AI</span>
            </span>
          </Link>

          <nav className="hidden md:flex items-center gap-7">
            {tabs.map((tab) => {
              const active = pathname === tab.href;
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`font-mono text-[11px] uppercase tracking-[.1em] transition-colors ${
                    active
                      ? "text-text-primary"
                      : "text-text-secondary hover:text-text-primary"
                  }`}
                >
                  {tab.label}
                  <span
                    className={`mt-1 block h-0.5 w-full rounded-sm transition-colors ${
                      active ? "bg-accent" : "bg-transparent"
                    }`}
                  />
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Right: Workspace Switcher, New Video, User Menu */}
        <div className="flex items-center gap-3.5">
          {/* Workspace Switcher */}
          {workspaces.length > 0 && (
            <div className="relative hidden sm:block">
              <button
                onClick={() => setIsWorkspaceOpen(!isWorkspaceOpen)}
                className="flex items-center gap-2 rounded-chip border border-border bg-surface px-3 py-1.5 font-mono text-[10px] uppercase tracking-[.05em] text-text-secondary transition-colors hover:text-text-primary hover:border-text-muted"
              >
                <span>{activeWorkspace?.name || "Select Workspace"}</span>
                <ChevronDown className="h-3 w-3 opacity-70" />
              </button>

              {isWorkspaceOpen && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setIsWorkspaceOpen(false)} />
                  <div className="absolute right-0 mt-2 w-56 origin-top-right rounded-card border border-border bg-surface-raised p-1 shadow-card-hover z-20">
                    <div className="px-3 py-2 font-mono text-[9px] uppercase tracking-[.13em] text-text-muted border-b border-border mb-1">
                      Switch Workspace
                    </div>
                    {workspaces.map((w) => (
                      <button
                        key={w.id}
                        onClick={() => {
                          switchWorkspace(w.id);
                          setIsWorkspaceOpen(false);
                        }}
                        className={`flex w-full items-center justify-between rounded-chip px-3 py-2 text-left text-xs transition-colors ${
                          w.id === activeWorkspace?.id
                            ? "bg-accent/15 text-accent font-medium"
                            : "text-text-secondary hover:bg-surface hover:text-text-primary"
                        }`}
                      >
                        {w.name}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          {/* New Video CTA — the one green on this page that means "go". */}
          <Link
            href="/generate"
            className="flex items-center gap-2 rounded-card bg-accent px-4 pt-2 pb-1.5 font-display text-[15px] font-extrabold uppercase tracking-[.02em] text-accent-ink transition-all hover:brightness-110 hover:-translate-y-px"
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={3} />
            <span>New Video</span>
          </Link>

          {/* User Profile Menu */}
          <div className="relative">
            <button
              onClick={() => setIsUserOpen(!isUserOpen)}
              className="flex h-[34px] w-[34px] items-center justify-center rounded-chip bg-surface border border-border font-mono text-[10px] text-text-secondary transition-colors hover:border-text-muted hover:text-text-primary"
            >
              {user.email.substring(0, 2).toUpperCase()}
            </button>

            {isUserOpen && (
              <>
                <div className="fixed inset-0 z-10" onClick={() => setIsUserOpen(false)} />
                <div className="absolute right-0 mt-2 w-48 origin-top-right rounded-card border border-border bg-surface-raised p-1 shadow-card-hover z-20">
                  <div className="px-3 py-2 font-mono text-[9px] text-text-muted border-b border-border truncate mb-1 tracking-[.04em]">
                    {user.email}
                  </div>
                  <Link
                    href="/settings"
                    onClick={() => setIsUserOpen(false)}
                    className="flex w-full items-center gap-2 rounded-chip px-3 py-2 text-left text-xs text-text-secondary hover:bg-surface hover:text-text-primary transition-colors"
                  >
                    <Settings className="h-3.5 w-3.5" />
                    <span>Settings</span>
                  </Link>
                  <button
                    onClick={() => {
                      setIsUserOpen(false);
                      logout();
                    }}
                    className="flex w-full items-center gap-2 rounded-chip px-3 py-2 text-left text-xs text-error hover:bg-surface/50 transition-colors"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    <span>Sign out</span>
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
