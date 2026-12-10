import { 
  UserSchema, User,
  ProjectSchema, Project,
  JobSchema, Job,
  ApiKeySchema, ApiKey,
  WorkspaceSchema, Workspace,
  TokenResponse
} from "../types/api";
import { z } from "zod";

class ApiClientError extends Error {
  status: number;
  details?: any;

  constructor(message: string, status: number, details?: any) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.details = details;
  }
}

// Track active workspace ID globally in memory (persisted across page navigations in React Context).
// Seed from localStorage so requests fired before the auth context finishes
// loading workspaces still carry the x-workspace-id header.
let activeWorkspaceId: string | null =
  typeof window !== "undefined" ? localStorage.getItem("active_workspace_id") : null;

export function setActiveWorkspaceId(id: string | null) {
  activeWorkspaceId = id;
}

export function getActiveWorkspaceId(): string | null {
  return activeWorkspaceId;
}

async function request<T>(
  url: string,
  options: RequestInit = {},
  schema?: z.ZodSchema<T>
): Promise<T> {
  const headers = new Headers(options.headers || {});
  
  if (activeWorkspaceId) {
    headers.set("x-workspace-id", activeWorkspaceId);
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  // Skip 401 redirects - no-auth mode
  // if (response.status === 401) { ... }

  if (!response.ok) {
    let details: any = null;
    try {
      details = await response.json();
    } catch {
      try {
        details = await response.text();
      } catch {}
    }
    throw new ApiClientError(
      details?.error || details?.detail || `HTTP error ${response.status}`,
      response.status,
      details
    );
  }

  // Handle empty responses
  if (response.status === 204) {
    return {} as T;
  }

  const data = await response.json();

  if (schema) {
    const parseResult = schema.safeParse(data);
    if (!parseResult.success) {
      console.error("API response schema validation failed:", parseResult.error);
      // Return raw data as fallback in production, or throw error
      return data as T;
    }
    return parseResult.data;
  }

  return data as T;
}

export const api = {
  auth: {
    login: async (credentials: { email: string; password: string }): Promise<void> => {
      await request("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(credentials),
      });
    },

    register: async (credentials: { email: string; password: string }): Promise<void> => {
      await request("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(credentials),
      });
    },

    logout: async (): Promise<void> => {
      await request("/api/auth/logout", { method: "POST" });
    },

    me: async (): Promise<User> => {
      return request("/api/auth/me", { method: "GET" }, UserSchema);
    },
  },

  projects: {
    list: async (): Promise<Project[]> => {
      return request("/api/proxy/projects", { method: "GET" }, z.array(ProjectSchema));
    },

    create: async (data: {
      title: string;
      script: string;
      duration: number;
      aspect_ratio: string;
      style: string;
    }): Promise<Project> => {
      // Use simple no-auth endpoint
      const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
      return request(`${backendUrl}/api/v1/simple/projects`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      }, ProjectSchema);
    },

    get: async (id: string): Promise<Project> => {
      return request(`/api/proxy/projects/${id}`, { method: "GET" }, ProjectSchema);
    },

    delete: async (id: string): Promise<void> => {
      await request(`/api/proxy/projects/${id}`, { method: "DELETE" });
    },
  },

  jobs: {
    list: async (): Promise<Job[]> => {
      return request("/api/proxy/jobs", { method: "GET" }, z.array(JobSchema));
    },

    create: async (data: { project_id: string }): Promise<Job> => {
      // Use simple no-auth endpoint
      const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
      return request(`${backendUrl}/api/v1/simple/jobs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      }, JobSchema);
    },

    get: async (id: string): Promise<Job> => {
      // Use simple no-auth endpoint
      const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
      return request(`${backendUrl}/api/v1/simple/jobs/${id}`, {
        method: "GET"
      }, JobSchema);
    },

    getOutput: async (id: string): Promise<{ job_id: string; video_url: string; subtitle_url?: string | null }> => {
      // Use direct video endpoint that doesn't require authentication
      const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";
      const videoUrl = `${backendUrl}/api/v1/simple/jobs/${id}/video`;
      return {
        job_id: id,
        video_url: videoUrl,
        subtitle_url: null
      };
    },
    
    getAssets: async (id: string): Promise<any[]> => {
      return request(`/api/proxy/jobs/${id}/assets`, { method: "GET" });
    }
  },

  apiKeys: {
    list: async (): Promise<ApiKey[]> => {
      return request("/api/proxy/keys", { method: "GET" }, z.array(ApiKeySchema));
    },

    create: async (name: string): Promise<{ api_key: string; id: string; name: string }> => {
      return request("/api/proxy/keys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
    },

    revoke: async (id: string): Promise<void> => {
      await request(`/api/proxy/keys/${id}`, { method: "DELETE" });
    },
  },

  workspaces: {
    list: async (): Promise<Workspace[]> => {
      return request("/api/proxy/workspaces", { method: "GET" }, z.array(WorkspaceSchema));
    },
    
    update: async (id: string, name: string): Promise<Workspace> => {
      return request(`/api/proxy/workspaces/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      }, WorkspaceSchema);
    }
  }
};
