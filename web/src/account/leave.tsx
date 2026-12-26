"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { auth } from "@/auth/client";
import { useTaste } from "@/kitchen/store";
import { signingOut } from "./profile-keeper";
import { BigButton, Field, Problem, Sheet } from "./sheet";

/** Allergies are private. The next person at this computer must not see them. */
function useGone() {
  const router = useRouter();
  const forget = useTaste((s) => s.forget);
  return () => {
    signingOut.now = false;
    forget();
    router.push("/");
  };
}

export function useSignOut() {
  const gone = useGone();
  return async () => {
    signingOut.now = true;
    const { error } = await auth.signOut();
    if (!error) gone();
    else signingOut.now = false;
  };
}

export function DeleteAccount({ onClose }: { onClose: () => void }) {
  const gone = useGone();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Sheet label="Delete my account" onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">Really go?</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem("");
          const password = String(new FormData(e.currentTarget).get("password"));
          signingOut.now = true;
          const { error } = await auth.deleteUser({ password });
          if (error) signingOut.now = false;
          setBusy(false);
          if (error) setProblem(error.code === "INVALID_PASSWORD" ? "The password is wrong." : error.code === "SHARED_ACCOUNT" ? "This is a shared test account. It stays." : "That did not work. Try again.");
          else gone();
        }}
        className="mt-4 space-y-4"
      >
        <p>Your profile, keys, dabba and orders are deleted. Nobody can bring them back.</p>
        <Field label="Password" name="password" type="password" autoComplete="current-password" />
        <Problem>{problem}</Problem>
        <BigButton type="submit" busy={busy} style={{ background: "#b3231a" }}>
          Delete everything
        </BigButton>
      </form>
    </Sheet>
  );
}
