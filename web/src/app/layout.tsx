import "@fontsource-variable/anek-latin";
import "@fontsource/hind/400.css";
import "@fontsource/hind/600.css";
import "@fontsource/modak/400.css";
import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Twiggy Genie: food that knows what you can't have",
  description: "Pick your heat, ban what you can't eat, and spin the thali. Every dish is checked first.",
};

export const viewport: Viewport = { themeColor: "#ffc72c" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="antialiased">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
