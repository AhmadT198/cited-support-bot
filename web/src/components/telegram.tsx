"use client";
import { useSession } from "@/lib/session";
import { TELEGRAM } from "@/lib/shop";

export function TelegramButton() {
  const { telegramLink } = useSession();
  const bot = TELEGRAM;
  if (!bot) return null;
  // Set at the last moment, because the visitor's copy may be made after this was drawn
  const aim = (e: { currentTarget: HTMLAnchorElement }) => { e.currentTarget.href = telegramLink(bot); };
  return <a className="btn quiet" href={bot} onPointerDown={aim} onClick={aim}>Open in Telegram</a>;
}
