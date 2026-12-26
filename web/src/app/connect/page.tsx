import type { Metadata } from "next";
import { Suspense } from "react";
import { Allow } from "@/account/allow";

export const metadata: Metadata = {
  title: "Twiggy Genie: let an app order for me",
  robots: { index: false, follow: false },
};

export default function Page() {
  return (
    <main className="min-h-dvh bg-[#ffc72c]">
      <Suspense>
        <Allow />
      </Suspense>
    </main>
  );
}
