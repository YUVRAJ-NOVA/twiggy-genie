/** The share sheet of a phone, or the clipboard. */
export async function hand(what: { text?: string; url?: string; title?: string }): Promise<"shared" | "copied" | "no"> {
  const phone = matchMedia("(pointer: coarse)").matches;
  try {
    if (phone && navigator.share) {
      await navigator.share(what);
      return "shared";
    }
    await navigator.clipboard.writeText([what.text, what.url].filter(Boolean).join("\n"));
    return "copied";
  } catch {
    return "no"; // Closed the share sheet, or the browser does not allow it.
  }
}
