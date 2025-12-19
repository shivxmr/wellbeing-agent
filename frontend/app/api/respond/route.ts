import { NextResponse } from "next/server";

export async function POST(req: Request) {
  const backendUrl = process.env.BACKEND_URL || "http://localhost:8000";
  const body = await req.text();

  const upstream = await fetch(`${backendUrl}/v1/wellbeing/respond`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-request-id": req.headers.get("x-request-id") || crypto.randomUUID(),
    },
    body,
    cache: "no-store",
  });

  const text = await upstream.text();
  return new NextResponse(text, {
    status: upstream.status,
    headers: {
      "content-type": upstream.headers.get("content-type") || "application/json",
      "x-request-id": upstream.headers.get("x-request-id") || "",
    },
  });
}

