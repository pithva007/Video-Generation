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

  return (
    <header className="sticky top-0 z-50 border-b border-border bg-background/80 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Left: Logo and Main Nav */}
        <div className="flex items-center gap-8">
          <Link href="/" className="flex items-center gap-2 font-bold text-text-primary tracking-tight">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent text-white">
              <Video className="h-5 w-5" />
            </div>
            <span>Studio<span className="text-accent">AI</span></span>
          </Link>
          
          <nav className="hidden md:flex items-center gap-6">
            <Link 
              href="/" 
              className={`text-sm font-medium transition-colors ${
                pathname === "/" ? "text-text-primary" : "text-text-secondary hover:text-text-primary"
              }`}
            >
              Dashboard
            </Link>
            <Link 
              href="/projects" 
              className={`text-sm font-medium transition-colors ${
                pathname === "/projects" ? "text-text-primary" : "text-text-secondary hover:text-text-primary"
              }`}
            >
              Projects
            </Link>
            <Link 
              href="/settings" 
              className={`text-sm font-medium transition-colors ${
                pathname === "/settings" ? "text-text-primary" : "text-text-secondary hover:text-text-primary"
              }`}
            >
              Settings
            </Link>
          </nav>
        </div>

        {/* Right: Workspace Switcher, New Video, User Menu */}
        <div className="flex items-center gap-4">
          {/* Workspace Switcher */}
          {workspaces.length > 0 && (
            <div className="relative">
              <button 
                onClick={() => setIsWorkspaceOpen(!isWorkspaceOpen)}
                className="flex items-center gap-2 rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-secondary transition-colors hover:text-text-primary hover:bg-surface-raised"
              >
                <span>{activeWorkspace?.name || "Select Workspace"}</span>
                <ChevronDown className="h-3 w-3" />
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

          {/* New Video CTA */}
          <Link
            href="/generate"
            className="flex items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-accent-hover"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Video</span>
          </Link>

          {/* User Profile Menu */}
          <div className="relative">
            <button
              onClick={() => setIsUserOpen(!isUserOpen)}
              className="flex h-8 w-8 items-center justify-center rounded-full bg-surface-raised border border-border text-xs font-bold text-accent transition-colors hover:bg-surface"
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
