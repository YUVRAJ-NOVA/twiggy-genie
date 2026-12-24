"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { useState } from "react";
import { QuestionCard } from "@/account/question-card";
import { ProfileKeeper } from "@/account/profile-keeper";
import { CartKeeper } from "@/cart/keeper";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <ProfileKeeper />
        {children}
        <CartKeeper />
        <QuestionCard />
      </MotionConfig>
    </QueryClientProvider>
  );
}
