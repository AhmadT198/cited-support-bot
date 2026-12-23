import { NextResponse, type NextRequest } from "next/server";

/** Tells the service who is asking. It believes this only with the secret, so nobody can get around
 *  the limits by calling the service directly with a made-up address. */
export function proxy(req: NextRequest) {
  const headers = new Headers(req.headers);
  headers.delete("x-visitor");
  headers.delete("x-site-secret");
  if (process.env.SITE_SECRET) {
    headers.set("x-site-secret", process.env.SITE_SECRET);
    // Only Vercel's own header counts: anywhere else a visitor could write it themselves
    headers.set("x-visitor", (process.env.VERCEL && req.headers.get("x-real-ip")) || "unknown");
  }
  return NextResponse.next({ request: { headers } });
}
export const config = { matcher: "/api/:path*" };
