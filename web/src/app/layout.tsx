import type { Metadata, Viewport } from "next";
import { Bricolage_Grotesque } from "next/font/google";
import type { ReactNode } from "react";
import { Shell } from "@/components/shell";
import "./globals.css";

const font = Bricolage_Grotesque({ subsets: ["latin"], axes: ["opsz"], display: "swap", variable: "--font" });

export const metadata: Metadata = {
  title: { default: "Cited Answers: a support bot that shows its sources", template: "%s | Cited Answers" },
  description: "A support bot that answers only from a business's own documents and shows the exact passage behind every answer.",
};
export const viewport: Viewport = {
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#ff9584" }, { media: "(prefers-color-scheme: dark)", color: "#13233f" }],
};

// Before the first paint, so a saved choice doesn't flash the other colours
const theme = `try{const t=localStorage.getItem("theme");if(t==="night"||t==="coral")document.documentElement.dataset.theme=t}catch{}`;

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={font.variable} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: theme }} /></head>
      <body><Shell>{children}</Shell></body>
    </html>
  );
}
