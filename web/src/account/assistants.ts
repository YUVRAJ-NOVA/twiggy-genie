/** What each AI app needs to find Twiggy. The formats come from the documentation of each app. */

type Setup = {
  /** Opens the app with everything filled in. */
  link?: string;
  /** Everything to paste, with the key already inside. */
  paste: string;
  where: string;
};

const pretty = (value: unknown) => JSON.stringify(value, null, 2);

const command = (tool: string) => (url: string, key: string): Setup => ({
  paste: `${tool} mcp add --transport http twiggy ${url} --header "Authorization: Bearer ${key}"`,
  where: "Paste it into a terminal.",
});

export const ASSISTANTS: Record<string, (url: string, key: string) => Setup> = {
  Claude: (url, key) => ({
    // Claude Desktop starts a small helper, which adds the key. No space after the colon: on
    // Windows it would be cut there.
    paste: pretty({
      mcpServers: {
        twiggy: {
          command: "npx",
          args: ["-y", "mcp-remote", url, "--header", "Authorization:${TWIGGY_KEY}"],
          env: { TWIGGY_KEY: `Bearer ${key}` },
        },
      },
    }),
    where: "In Claude Desktop: Settings, Developer, Edit Config. Paste, save, then quit and open Claude again. Needs Node.js.",
  }),
  "Claude Code": command("claude"),
  Cursor: (url, key) => {
    const server = { url, headers: { Authorization: `Bearer ${key}` } };
    const config = encodeURIComponent(btoa(JSON.stringify(server)));
    return {
      link: `cursor://anysphere.cursor-deeplink/mcp/install?name=twiggy&config=${config}`,
      paste: pretty({ mcpServers: { twiggy: server } }),
      where: "Or paste it into the file .cursor/mcp.json in your home folder.",
    };
  },
  "VS Code": (url, key) => {
    const server = { type: "http", url, headers: { Authorization: `Bearer ${key}` } };
    return {
      link: `vscode:mcp/install?${encodeURIComponent(JSON.stringify({ name: "twiggy", ...server }))}`,
      paste: pretty({ servers: { twiggy: server } }),
      where: "Or paste it into the file .vscode/mcp.json in your project.",
    };
  },
  "Gemini CLI": command("gemini"),
  Other: (url, key) => ({
    paste: `${url}\nAuthorization: Bearer ${key}`,
    where: "Any app that can use an MCP server needs this address and this header.",
  }),
};
