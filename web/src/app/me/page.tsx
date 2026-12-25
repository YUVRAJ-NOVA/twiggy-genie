import type { Metadata } from "next";
import { Me } from "@/account/me";

export const metadata: Metadata = { title: "Twiggy Genie: my account" };

export default function Page() {
  return <Me />;
}
