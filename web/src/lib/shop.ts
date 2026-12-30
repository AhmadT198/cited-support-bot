/** The same list as api/src/bot/demo.py. A test compares them. */
export const SUGGESTIONS = [
  "Can I return opened headphones after 20 days?",
  "My robot vacuum is blinking red",
  "Do you ship to Germany?",
  "Do you match prices from other shops?",
];
export const HEADLINE = SUGGESTIONS[0]!;
export const NOT_COVERED = SUGGESTIONS[3]!;
export const ORDER = { question: "Where's my order #1042?", email: "sam@example.com" };
export const POLICY = "Returns Policy";
export const NEWER_POLICY = "/demo/returns-policy-v3.pdf";
export const MAX_QUESTION = 500;
export const MAX_FILE = 4_000_000;
export const TELEGRAM = process.env.NEXT_PUBLIC_TELEGRAM_URL;
