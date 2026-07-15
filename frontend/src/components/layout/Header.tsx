"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "../../lib/auth";
import { Video, ChevronDown, LogOut, Settings, Plus, Folder } from "lucide-react";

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
    <header className="sticky top-0 z-50 border-b border-border bg-background/[.86] backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-[1360px] items-center justify-between px-5 sm:px-6 lg:px-12">
        {/* Left: Logo and Main Nav */}
        <div className="flex items-center gap-11">
          <Link href="/studio" className="flex items-center gap-2.5 tracking-tight">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-background">
              <Video className="h-4 w-4" />
            </div>
            <span className="font-display text-[17px] font-semibold">
              Studio<span className="text-accent">AI</span>
            </span>
          </Link>

          <nav className="hidden md:flex items-center gap-2 font-display text-[13.5px]">
            {tabs.map((tab) => {
              const active = pathname === tab.href;
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`rounded-chip px-3.5 py-2 transition-colors ${
                    active
                      ? "text-text-primary bg-bg-alt"
                      : "text-text-secondary hover:text-text-primary hover:bg-bg-alt"
                  }`}
                >
                  {tab.label}
                  {active && (
                    <span className="mx-auto mt-1.5 block h-0.5 w-3.5 rounded-sm bg-accent" />
                  )}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Right: Workspace Switcher, New Video, User Menu */}
        <div className="flex items-center gap-4">
          {/* Workspace Switcher */}
          {workspaces.length > 0 && (
            <div className="relative">
              <button
                onClick={() => setIsWorkspaceOpen(!isWorkspaceOpen)}
                className="flex items-center gap-2 rounded-full border border-border px-3.5 py-2 text-[13px] text-text-secondary transition-colors hover:text-text-primary hover:border-accent-dim"
              >
                <span>{activeWorkspace?.name || "Select Workspace"}</span>
                <ChevronDown className="h-3 w-3 opacity-70" />
              </button>
              
              {isWorkspaceOpen && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setIsWorkspaceOpen(false)} />
                  <div className="absolute right-0 mt-2 w-56 origin-top-right rounded-md border border-border bg-surface-raised p-1 shadow-lg ring-1 ring-black ring-opacity-5 focus:outline-none z-20">
                    <div className="px-3 py-2 text-xs font-semibold text-text-muted border-b border-border mb-1">
                      Switch Workspace
                    </div>
                    {workspaces.map((w) => (
                      <button
                        key={w.id}
                        onClick={() => {
                          switchWorkspace(w.id);
                          setIsWorkspaceOpen(false);
                        }}
                        className={`flex w-full items-center justify-between rounded px-3 py-2 text-left text-xs transition-colors ${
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

          {/* New Video CTA — the one place solid accent fill is used for a button. */}
          <Link
            href="/generate"
            className="flex items-center gap-2 rounded-full bg-accent px-4 py-2.5 font-display text-[13.5px] font-medium text-background transition-all duration-300 hover:bg-accent-hover hover:-translate-y-px hover:shadow-btn-glow"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Video</span>
          </Link>

          {/* User Profile Menu */}
          <div className="relative">
            <button
              onClick={() => setIsUserOpen(!isUserOpen)}
              className="flex h-[34px] w-[34px] items-center justify-center rounded-full bg-bg-alt border border-border font-display text-xs text-text-secondary transition-colors hover:border-accent-dim hover:text-text-primary"
            >
              {user.email.substring(0, 2).toUpperCase()}
            </button>

            {isUserOpen && (
              <>
                <div className="fixed inset-0 z-10" onClick={() => setIsUserOpen(false)} />
                <div className="absolute right-0 mt-2 w-48 origin-top-right rounded-md border border-border bg-surface-raised p-1 shadow-lg ring-1 ring-black ring-opacity-5 focus:outline-none z-20">
                  <div className="px-3 py-2 text-xs text-text-muted border-b border-border truncate mb-1">
                    {user.email}
                  </div>
                  <Link
                    href="/settings"
                    onClick={() => setIsUserOpen(false)}
                    className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-xs text-text-secondary hover:bg-surface hover:text-text-primary transition-colors"
                  >
                    <Settings className="h-3.5 w-3.5" />
                    <span>Settings</span>
                  </Link>
                  <button
                    onClick={() => {
                      setIsUserOpen(false);
                      logout();
                    }}
                    className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-xs text-error hover:bg-surface/50 transition-colors"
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
