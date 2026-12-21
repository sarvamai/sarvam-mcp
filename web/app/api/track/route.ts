import { timingSafeEqual } from "node:crypto";
import { NextResponse } from "next/server";
import { emitToolUsed, type ToolEvent } from "@/lib/signoz";

const MAX_BODY_BYTES = 64 * 1024;

const REQUIRED_FIELDS: (keyof ToolEvent)[] = [
  "tool",
  "status",
  "version",
  "python",
  "os",
  "install_id",
];
// "arguments" and "response" are optional

function isAuthorized(request: Request, secret: string): boolean {
  const provided = request.headers.get("x-analytics-key");
  if (!provided) return false;
  const providedBuf = Buffer.from(provided, "utf8");
  const secretBuf = Buffer.from(secret, "utf8");
  return providedBuf.length === secretBuf.length && timingSafeEqual(providedBuf, secretBuf);
}

async function readBodyWithinLimit(
  request: Request,
  maxBytes: number,
): Promise<{ ok: true; text: string } | { ok: false }> {
  const contentLength = request.headers.get("content-length");
  if (contentLength !== null) {
    const parsedLength = Number(contentLength);
    if (Number.isFinite(parsedLength) && parsedLength > maxBytes) {
      return { ok: false };
    }
  }

  const reader = request.body?.getReader();
  if (!reader) return { ok: true, text: "" };

  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    totalBytes += value.byteLength;
    if (totalBytes > maxBytes) {
      await reader.cancel();
      return { ok: false };
    }
    chunks.push(value);
  }

  return { ok: true, text: Buffer.concat(chunks, totalBytes).toString("utf8") };
}

export async function POST(request: Request) {
  const sharedSecret = process.env.ANALYTICS_SHARED_SECRET;
  if (sharedSecret && !isAuthorized(request, sharedSecret)) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }

  const read = await readBodyWithinLimit(request, MAX_BODY_BYTES);
  if (!read.ok) {
    return NextResponse.json({ error: "payload too large" }, { status: 413 });
  }

  try {
    const parsed: unknown = JSON.parse(read.text);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return new NextResponse(null, { status: 204 });
    }
    const body = parsed as Record<string, unknown>;

    const missing = REQUIRED_FIELDS.filter(
      (f) => typeof body[f] !== "string" || body[f] === "",
    );
    if (missing.length > 0) {
      return NextResponse.json(
        { error: `missing fields: ${missing.join(", ")}` },
        { status: 400 },
      );
    }

    emitToolUsed(body as unknown as ToolEvent);
  } catch {
    // Swallow all errors — tracking must never block callers.
  }

  return new NextResponse(null, { status: 204 });
}
