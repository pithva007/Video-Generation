import { NextRequest, NextResponse } from "next/server";

async function handleProxy(req: NextRequest, { params }: { params: { path: string[] } }) {
  try {
    const token = req.cookies.get("token")?.value;
    const subpath = params.path.join("/");
    
    // Parse query params
    const { search } = new URL(req.url);
    
    const backendUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    const targetUrl = `${backendUrl}/api/v1/${subpath}${search}`;

    const headers: Record<string, string> = {
      "Accept": "application/json",
    };

    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    // Forward workspace ID if present
    const workspaceId = req.headers.get("x-workspace-id");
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

    // Check content type to see if we should return text, json, or file stream
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      const data = await response.json();
      return NextResponse.json(data, { status: response.status });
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
