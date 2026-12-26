import type { Metadata } from "next";
import { Suspense } from "react";
import { Join } from "@/party/join";

export const metadata: Metadata = {
  title: "Add your food to our dabba",
  description: "Everyone picks their own dish. Every dish is checked against your own allergies.",
  // A link is a secret between friends.
  robots: { index: false, follow: false },
};

async function Party({ params }: { params: Promise<{ code: string }> }) {
  return <Join code={(await params).code} />;
}

export default function Page({ params }: PageProps<"/join/[code]">) {
  return (
    <main className="min-h-dvh bg-[#ffc72c]">
      <Suspense>
        <Party params={params} />
      </Suspense>
    </main>
  );
}
