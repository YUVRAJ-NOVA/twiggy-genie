/**
 * AI apps that people chat with every day, and how each one adds Twiggy. The person signs in and
 * presses "Allow", so nobody ever sees or copies a key.
 *
 * Menu names and conditions come from the help page of each app (checked in December 2026).
 */
export type Assistant = {
  /** Where to add Twiggy. */
  open: string;
  steps: string[];
  /** What to know before starting. */
  note?: string;
};

export const ASSISTANTS: Record<string, Assistant> = {
  Claude: {
    open: "https://claude.ai/customize/connectors",
    steps: ["Add custom connector", "Paste the link, then Add", "Connect"],
    note: "Works with a free account. Set it up on a computer, then use it on your phone too.",
  },
  ChatGPT: {
    open: "https://chatgpt.com/plugins",
    steps: ["Press +, then Add custom MCP server", "Paste the link, choose OAuth", "Create as a plugin"],
    note: "Ordering needs ChatGPT Business, Enterprise or Edu. Pro can only look.",
  },
  Perplexity: {
    open: "https://www.perplexity.ai",
    steps: ["Plugins, then Add custom", "Add MCP connector, then Remote", "Paste the link"],
    note: "Needs Pro, Max or Enterprise.",
  },
  Grok: {
    open: "https://grok.com/connectors",
    steps: ["New Connector", "Custom", "Paste the link"],
  },
  Mistral: {
    open: "https://chat.mistral.ai",
    steps: ["Connectors, then Add Connector", "Custom MCP Connector", "Paste the link"],
    note: "Works with a free account.",
  },
  Gemini: {
    open: "https://gemini.google.com",
    steps: ["Settings, then Connected Apps", "Add a custom app", "Paste the link"],
    note: "Google allows this only in the US for now.",
  },
};
