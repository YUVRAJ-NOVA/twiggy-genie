"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import type { Profile } from "@/account/api";
import { useProfile } from "@/account/profile-keeper";
import { SignIn, WhatIEat } from "@/account/sign-in";
import { auth } from "@/auth/client";
import type { PlateDish } from "@/kitchen/api";
import { GenieChat } from "@/genie/chat";
import { BillSheet } from "@/order/bill";
import { useNews } from "@/order/live";
import { Tracker } from "@/order/tracker";
import { Panel } from "./panel";
import { useCartUi, usePutDish } from "./use-cart";

/** The cart belongs to one person. A dish chosen by a visitor waits here until we know who it is. */
export function CartKeeper() {
  const { waiting, wait, bill, setBill } = useCartUi();
  const session = auth.useSession();
  useNews();
  const { data: profile } = useProfile();
  const put = usePutDish();
  const client = useQueryClient();
  const [signingIn, setSigningIn] = useState(false);
  const [askedFor, setAskedFor] = useState<PlateDish | null>(null);
  if (!waiting && askedFor) setAskedFor(null);
  if (waiting && waiting !== askedFor && !session.data && !session.isPending) {
    setAskedFor(waiting);
    setSigningIn(true);
  }

  const id = session.data?.user.id;

  const closeBill = useCallback(() => setBill(false), [setBill]);

  const ready = !!waiting && !!profile?.allergens && !signingIn;
  useEffect(() => {
    if (!ready || !waiting) return;
    wait(null);
    void put(waiting, 1);
    // Once per waiting dish, not whenever something else changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, waiting]);

  return (
    <>
      <GenieChat />
      <Panel />
      <Tracker />
      {bill && id && <BillSheet onClose={closeBill} />}
      {signingIn && (
        <SignIn
          onClose={async () => {
            // Closed without signing in: forget the dish, so it does not turn up later.
            if (!(await auth.getSession()).data) wait(null);
            setSigningIn(false);
          }}
        />
      )}
      {waiting && !signingIn && profile && !profile.allergens && (
        <WhatIEat
          onDone={() => {
            if (!client.getQueryData<Profile>(["me", id])?.allergens) wait(null);
          }}
        />
      )}
    </>
  );
}
