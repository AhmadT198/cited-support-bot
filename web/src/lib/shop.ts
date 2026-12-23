/** The same list as api/src/bot/demo.py. A test compares them. */
export const SUGGESTIONS = [
  "Can I return an opened stove after 20 days?",
  "My stove burns with a yellow flame",
  "Do you ship to Germany?",
  "Do you rent tents for festivals?",
];
export const HEADLINE = SUGGESTIONS[0]!;
export const ORDER = { question: "Where's my order #1042?", email: "sam@example.com" };
export const NEWER_POLICY = "/demo/returns-policy-v3.pdf";
export const MAX_QUESTION = 500;
export const MAX_FILE = 5 * 1024 * 1024;
export const TELEGRAM = process.env.NEXT_PUBLIC_TELEGRAM_URL;
