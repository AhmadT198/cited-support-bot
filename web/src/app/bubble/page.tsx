import type { Metadata } from "next";
import { Chat } from "@/components/chat";

export const metadata: Metadata = { title: "Chat", robots: { index: false } };
export default function Page() {
  return <><h1 className="bubble-title">Demo Shop help</h1><Chat /></>;
}
