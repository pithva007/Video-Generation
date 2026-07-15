"use client";

import React, { createContext, useContext, useState, useEffect, ReactNode } from "react";
import { User, Workspace } from "../types/api";
import { api, setActiveWorkspaceId } from "./api-client";
import { useRouter } from "next/navigation";

interface AuthContextType {
  user: User | null;
  workspaces: Workspace[];
  activeWorkspace: Workspace | null;
  switchWorkspace: (id: string) => void;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<Workspace | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const router = useRouter();

  const loadUserData = async () => {
    try {
      // Fetch user profile
      const profile = await api.auth.me();
      setUser(profile);

      // Fetch workspaces
      const workspaceList = await api.workspaces.list();
      setWorkspaces(workspaceList);

      // Restore active workspace selection
      if (workspaceList.length > 0) {
        const storedWorkspaceId = localStorage.getItem("active_workspace_id");
        const found = workspaceList.find(w => w.id === storedWorkspaceId) || workspaceList[0];
        setActiveWorkspace(found);
        setActiveWorkspaceId(found.id);
        localStorage.setItem("active_workspace_id", found.id);
      }
    } catch (err) {
      // Not logged in or invalid token
      setUser(null);
      setWorkspaces([]);
      setActiveWorkspace(null);
      setActiveWorkspaceId(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadUserData();
  }, []);

  const switchWorkspace = (id: string) => {
    const found = workspaces.find(w => w.id === id);
    if (found) {
      setActiveWorkspace(found);
      setActiveWorkspaceId(found.id);
      localStorage.setItem("active_workspace_id", found.id);
      // Trigger a page refresh to clear stale caches of the previous workspace
      router.refresh();
    }
  };

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      await api.auth.login({ email, password });
      await loadUserData();
    } finally {
      setIsLoading(false);
    }
  };

  const register = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      await api.auth.register({ email, password });
    } finally {
      setIsLoading(false);
    }
  };

  const logout = async () => {
    setIsLoading(true);
    try {
      await api.auth.logout();
      setUser(null);
      setWorkspaces([]);
      setActiveWorkspace(null);
      setActiveWorkspaceId(null);
      localStorage.removeItem("active_workspace_id");
      router.push("/login");
    } finally {
      setIsLoading(false);
    }
  };

  const refreshUser = async () => {
    await loadUserData();
  };

  return (
    <AuthContext.Provider value={{
      user,
      workspaces,
      activeWorkspace,
      switchWorkspace,
      isLoading,
      login,
      register,
      logout,
      refreshUser
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
