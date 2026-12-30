"use client";
import { Menu, Moon, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { SessionProvider } from "@/lib/session";
import { ViewerProvider } from "./viewer";

const PAGES = [["/", "Chat"], ["/documents", "Documents"], ["/gaps", "Docs gaps"], ["/results", "Results"], ["/website", "Add to a website"]] as const;

function ThemeButton() {
  const flip = () => {
    const root = document.documentElement, dark = root.dataset.theme
      ? root.dataset.theme === "night" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "coral" : "night";
    try { localStorage.setItem("theme", root.dataset.theme); } catch {}
  };
  return <button className="icon-btn theme" onClick={flip} aria-label="Switch between light and dark"><Sun aria-hidden className="sun" /><Moon aria-hidden className="moon" /></button>;
}

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname(), bubble = path === "/bubble";
  const [menu, setMenu] = useState(false); // only phones have the button; elsewhere the links always show
  useEffect(() => {
    if (!menu) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(false); };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [menu]);
  return (
    <SessionProvider><ViewerProvider>
      <div className="bg" aria-hidden><i /><i /><i /><i /><i /></div>
      {!bubble && <>
        <a className="skip" href="#main">Skip to content</a>
        <header className="glass">
          <Link href="/" className="brand">Cited Answers</Link>
          <nav id="pages" aria-label="Main" data-open={menu || undefined}>{PAGES.map(([to, name]) => <Link key={to} href={to} aria-current={path === to ? "page" : undefined} onClick={() => setMenu(false)}>{name}</Link>)}</nav>
          <ThemeButton />
          <button className="icon-btn menu" onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="pages" aria-label="Menu">{menu ? <X aria-hidden /> : <Menu aria-hidden />}</button>
        </header>
      </>}
      <main id="main" className={bubble ? "in-bubble" : undefined}>{children}</main>
    </ViewerProvider></SessionProvider>
  );
}
