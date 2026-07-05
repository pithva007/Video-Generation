import { NextRequest, NextResponse } from "next/server";

// Most backend routes require an x-workspace-id header, but the client can
// only send it after its auth context loads (and stale tabs never send it).
// Resolve the user's first workspace server-side as a fallback, cached
// briefly per token to avoid a backend roundtrip on every request.
const workspaceCache = new Map<string, { id: string; expires: number }>();

async function resolveDefaultWorkspace(token: string, backendUrl: string): Promise<string | null> {
  const cached = workspaceCache.get(token);
  if (cached && cached.expires > Date.now()) {
    return cached.id;
  }
  try {
    const res = await fetch(`${backendUrl}/api/v1/workspaces`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) return null;
    const workspaces = await res.json();
    const id = Array.isArray(workspaces) && workspaces.length > 0 ? workspaces[0].id : null;
    if (id) {
      workspaceCache.set(token, { id, expires: Date.now() + 60_000 });
    }
    return id;
  } catch {
    return null;
  }
}

async function handleProxy(req: NextRequest, { params }: { params: { path: string[] } }) {
  try {
    const token = req.cookies.get("token")?.value;
    const subpath = params.path.join("/");

    // Parse query params
    const { search } = new URL(req.url);

    const backendUrl = process.env.BACKEND_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    const targetUrl = `${backendUrl}/api/v1/${subpath}${search}`;

    const headers: Record<string, string> = {
      "Accept": "application/json",
    };

    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    // Forward workspace ID if present; otherwise fall back to the user's
    // first workspace (single-workspace accounts are the norm here)
    let workspaceId = req.headers.get("x-workspace-id");
    if (!workspaceId && token && !subpath.startsWith("workspaces")) {
      workspaceId = await resolveDefaultWorkspace(token, backendUrl);
    }
    if (workspaceId) {
      headers["x-workspace-id"] = workspaceId;
    }

    // Forward request method and optional body
    const method = req.method;
    let body: any = undefined;

    if (method !== "GET" && method !== "HEAD") {
      const contentType = req.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        body = JSON.stringify(await req.json());
        headers["Content-Type"] = "application/json";
      } else {
        body = await req.text();
        headers["Content-Type"] = contentType;
      }
    }

    const response = await fetch(targetUrl, {
      method,
      headers,
      body,
      cache: "no-store",
    });

    if (response.status === 401) {
      // Token is invalid, clear it
      const res = NextResponse.json({ error: "Unauthorized" }, { status: 401 });
      res.cookies.set("token", "", { path: "/", expires: new Date(0) });
      return res;
    }

    // Statuses that must not carry a body (e.g. 204 from DELETE endpoints)
    if (response.status === 204 || response.status === 205 || response.status === 304) {
      return new NextResponse(null, { status: response.status });
    }

    // Check content type to see if we should return text, json, or file stream
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      const data = await response.json();
      // Jobs are identified as `job_id` by the backend but `id` by the UI;
      // expose both so all client versions work.
      const aliasId = (obj: any) => {
        if (obj && typeof obj === "object" && !Array.isArray(obj) && obj.job_id && !obj.id) {
          obj.id = obj.job_id;
        }
        return obj;
      };
      const aliased = Array.isArray(data) ? data.map(aliasId) : aliasId(data);
      return NextResponse.json(aliased, { status: response.status });
    } else {
      const data = await response.text();
      return new NextResponse(data, {
        status: response.status,
        headers: {
          "Content-Type": contentType,
        },
      });
    }
  } catch (error: any) {
    return NextResponse.json({ error: error.message || "Proxy request failed" }, { status: 500 });
  }
}

export {
  handleProxy as GET,
  handleProxy as POST,
  handleProxy as PUT,
  handleProxy as DELETE,
  handleProxy as PATCH,
  handleProxy as OPTIONS
};
