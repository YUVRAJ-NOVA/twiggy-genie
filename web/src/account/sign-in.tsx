"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { auth } from "@/auth/client";
import { AllergenPicker, DietPicker } from "@/kitchen/dock";
import { useTaste } from "@/kitchen/store";
import { saveProfile } from "./api";
import { BigButton, Field, Problem, Sheet } from "./sheet";

export const SHORTEST_PASSWORD = 10;

const PROBLEMS: Record<string, string> = {
  USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL: "This email already has an account. Sign in instead.",
  USER_ALREADY_EXISTS: "This email already has an account. Sign in instead.",
  INVALID_EMAIL_OR_PASSWORD: "The email or the password is wrong.",
  INVALID_EMAIL: "Check the email address.",
  INVALID_PASSWORD: "The password is wrong.",
  PASSWORD_COMPROMISED: "This password was stolen from another website before. Choose a different one.",
  SHARED_ACCOUNT: "This is a shared test account. Make your own to change this.",
  PASSWORD_TOO_SHORT: `Use at least ${SHORTEST_PASSWORD} letters or numbers.`,
};

export const explain = (error: { code?: string; status: number }) =>
  error.status === 429
    ? "Too many tries. Wait a minute."
    : (PROBLEMS[error.code ?? ""] ?? "That did not work. Check your internet and try again.");

export function SignIn({ onClose }: { onClose: () => void }) {
  const [isNew, setNew] = useState(true);
  const [step, setStep] = useState<"who" | "eats">("who");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function submit(form: FormData) {
    const [name, email, password] = ["name", "email", "password"].map((k) => String(form.get(k) ?? ""));
    setBusy(true);
    setProblem("");
    const { error } = isNew
      ? await auth.signUp.email({ name: name.trim(), email, password })
      : await auth.signIn.email({ email, password });
    setBusy(false);
    if (error) return setProblem(explain(error));
    if (isNew) setStep("eats");
    else onClose();
  }

  if (step === "eats") return <WhatIEat onDone={onClose} />;

  return (
    <Sheet label={isNew ? "Make an account" : "Sign in"} onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">{isNew ? "Hello!" : "Welcome back!"}</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
        className="mt-5 space-y-3.5"
      >
        {isNew && <Field label="Name" name="name" autoComplete="given-name" maxLength={60} pattern=".*\S.*" title="Your name" />}
        <Field label="Email" name="email" type="email" autoComplete="email" inputMode="email" maxLength={200} />
        <div className="relative">
          <Field
            label="Password"
            name="password"
            type={visible ? "text" : "password"}
            autoComplete={isNew ? "new-password" : "current-password"}
            minLength={isNew ? SHORTEST_PASSWORD : undefined}
            maxLength={128}
            placeholder={isNew ? `${SHORTEST_PASSWORD} or more letters` : undefined}
          />
          <button
            type="button"
            onClick={() => setVisible(!visible)}
            aria-pressed={visible}
            className="focus-ring absolute right-2 bottom-1 min-h-11 cursor-pointer rounded-xl px-3 font-display font-semibold underline underline-offset-4"
          >
            {visible ? "Hide" : "Show"}
          </button>
        </div>
        <Problem>{problem}</Problem>
        <BigButton type="submit" busy={busy}>
          {busy ? "One moment…" : isNew ? "Make my account" : "Sign in"}
        </BigButton>
      </form>
      <button
        type="button"
        onClick={() => {
          setNew(!isNew);
          setProblem("");
        }}
        className="focus-ring mx-auto mt-2 block min-h-11 cursor-pointer rounded-xl px-3 font-display font-semibold underline underline-offset-4"
      >
        {isNew ? "I already have an account" : "I am new here"}
      </button>
    </Sheet>
  );
}

/** Asked once, because "never told us" and "has no allergies" are very different. */
export function WhatIEat({ onDone }: { onDone: () => void }) {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  const { diet, avoid, city } = useTaste();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function confirm() {
    setBusy(true);
    setProblem("");
    try {
      const saved = await saveProfile({ diet, allergens: avoid, city });
      client.setQueryData(["me", id], saved);
      onDone();
    } catch {
      setProblem("Could not save this. Try again.");
      setBusy(false);
    }
  }

  return (
    <Sheet label="What you eat" onClose={onDone}>
      <h2 className="pr-10 font-modak text-4xl leading-none">What do you avoid?</h2>
      <p className="mt-4 font-display font-semibold">I eat</p>
      <div className="-mx-2 mt-1 *:w-full">
        <DietPicker />
      </div>
      <p className="mt-4 font-display font-semibold">Never serve me</p>
      <div className="-mx-3 mt-1 *:w-full">
        <AllergenPicker />
      </div>
      <div className="mt-5 space-y-3">
        <Problem>{problem}</Problem>
        <BigButton onClick={confirm} busy={busy}>
          {avoid.length ? "Yes, that is everything" : "I have no allergies"}
        </BigButton>
      </div>
    </Sheet>
  );
}
