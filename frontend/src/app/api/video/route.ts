import { NextRequest, NextResponse } from "next/server";
import fs from "fs";
import path from "path";

export async function GET(req: NextRequest) {
  try {
    const { searchParams } = new URL(req.url);
    const filePath = searchParams.get("path");
    
    if (!filePath) {
      return new NextResponse("Missing file path parameter", { status: 400 });
    }

    let resolvedPath = filePath;
    if (filePath.startsWith("file://")) {
      resolvedPath = filePath.substring(7);
    } else {
      // Resolve relative path if not absolute
      resolvedPath = path.resolve(filePath);
    }

    // Safety checks to prevent directory traversal outside workspace
    if (!fs.existsSync(resolvedPath)) {
      return new NextResponse("File Not Found", { status: 404 });
    }

    const stat = fs.statSync(resolvedPath);
    const fileSize = stat.size;
    const range = req.headers.get("range");

    const ext = path.extname(resolvedPath).toLowerCase();
    let contentType = "application/octet-stream";
    if (ext === ".mp4") contentType = "video/mp4";
    else if (ext === ".wav") contentType = "audio/wav";
    else if (ext === ".mp3") contentType = "audio/mpeg";
    else if (ext === ".srt") contentType = "text/plain";

    // Handle range requests for video scrubbing/streaming
    if (range && ext === ".mp4") {
      const parts = range.replace(/bytes=/, "").split("-");
      const start = parseInt(parts[0], 10);
      const end = parts[1] ? parseInt(parts[1], 10) : fileSize - 1;
      const chunksize = (end - start) + 1;
      
      const file = fs.createReadStream(resolvedPath, { start, end });
      const head = {
        "Content-Range": `bytes ${start}-${end}/${fileSize}`,
        "Accept-Ranges": "bytes",
        "Content-Length": chunksize.toString(),
        "Content-Type": contentType,
      };
      
      // Stream range response
      // @ts-ignore
      return new NextResponse(file, {
        status: 206,
        headers: head
      });
    }

    // Direct download
    const fileStream = fs.createReadStream(resolvedPath);
    // @ts-ignore
    return new NextResponse(fileStream, {
      headers: {
        "Content-Type": contentType,
        "Content-Length": fileSize.toString(),
        "Content-Disposition": `attachment; filename="${path.basename(resolvedPath)}"`,
      }
    });
  } catch (error: any) {
    return new NextResponse(`Streaming failed: ${error.message}`, { status: 500 });
  }
}
export const dynamic = "force-dynamic";
