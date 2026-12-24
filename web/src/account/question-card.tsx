"use client";

import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { useState, type ReactNode } from "react";
import { auth } from "@/auth/client";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, type Diet } from "@/kitchen/api";
import { AllergenIcon, DietMark } from "@/kitchen/icons";
import { useTaste } from "@/kitchen/store";
import { Refused, removeKey, saveProfile, type ProfileChange } from "./api";
import { useQuestion, type Question } from "./choices";
import { useProfile } from "./profile-keeper";
import { BigButton, Field, Problem, Sheet } from "./sheet";

/** Shows whatever Genie needs a yes for, wherever the person is. */
export function QuestionCard() {
  const { question, ask } = useQuestion();
  if (!question) return null;
  const close = () => ask(null);
  switch (question.about) {
    case "city":
      return <City key={question.to} question={question} onClose={close} />;
    case "allergen":
      return <Allow allergen={question.allergen} onClose={close} />;
    case "diet":
      return <Loosen to={question.to} onClose={close} />;
    case "key":
      return <DropKey apiKey={question.key} onClose={close} />;
  }
}

type CardProps = {
  title: string;
  picture: ReactNode;
  children: ReactNode;
  yes: string;
  no: string;
  careful?: boolean;
  onYes: () => Promise<void>;
  onClose: () => void;
};

/** "No" has the focus, so pressing Enter by habit changes nothing. */
function Card({ title, picture, children, yes, no, careful, onYes, onClose }: CardProps) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <Sheet label={title} onClose={onClose}>
      <div aria-hidden="true" className="-mx-6 -mt-7 mb-5 overflow-hidden rounded-t-[1.25rem] bg-[#ffc72c]">
        {picture}
      </div>
      <h2 className="font-modak text-4xl leading-[1.05] text-balance">{title}</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setProblem("");
          try {
            await onYes();
            onClose();
          } catch (e) {
            setProblem(e instanceof Refused ? e.message : "That did not work. Nothing was changed.");
            setBusy(false);
          }
        }}
      >
        <div className="mt-2 space-y-3 text-lg leading-snug">{children}</div>
        <div className="mt-5 space-y-2">
          <Problem>{problem}</Problem>
          <BigButton type="submit" busy={busy} style={careful ? { background: "#b3231a" } : undefined}>
            {busy ? "One moment…" : yes}
          </BigButton>
          <button
            type="button"
            data-focus
            onClick={onClose}
            className="focus-ring min-h-13 w-full cursor-pointer rounded-full border-2 border-coal px-6 font-display text-lg font-semibold"
          >
            {no}
          </button>
        </div>
      </form>
    </Sheet>
  );
}

/** Saves for someone who is signed in; for a visitor there is nothing to save. */
function useCommit() {
  const client = useQueryClient();
  const id = auth.useSession().data?.user.id;
  return async (change: ProfileChange) => {
    if (id) client.setQueryData(["me", id], await saveProfile(change));
    if (id) client.invalidateQueries({ queryKey: ["history", id] });
  };
}

function City({ question, onClose }: { question: Extract<Question, { about: "city" }>; onClose: () => void }) {
  const { to, km, food, what, position } = question;
  const setCity = useTaste((s) => s.setCity);
  // As it was when the question came up: after a yes the card must not change while it closes.
  const [city] = useState(() => useTaste.getState().city);
  const { data: profile } = useProfile();
  const commit = useCommit();
  const [address, setAddress] = useState("");
  const there = profile?.places.find((p) => p.city === to)?.address;

  return (
    <Card
      title={`${to} chalein?`}
      picture={<Road from={city} to={to} km={km} food={food} />}
      yes={`Yes, I am in ${to}`}
      no={`No, stay in ${city}`}
      onClose={onClose}
      onYes={async () => {
        await commit({
          city: to,
          ...(address.trim() && { address: address.trim() }),
          ...position,
          ...(profile?.city && { leaving: { city: profile.city } }),
        });
        setCity(to);
      }}
    >
      <p>
        {what && km ? `${what[0].toUpperCase()}${what.slice(1)} cannot travel ${km} km. ` : ""}
        {position ? `It looks like you are in ${to}. Is that right?` : `Are you in ${to} now?`}
      </p>
      {there && (
        <p className="rounded-2xl bg-[#f1ece2] px-4 py-3">
          Bring it to <b className="font-semibold">{there}</b>
        </p>
      )}
      {profile && !there && (
        <Field
          label={`Where in ${to}?`}
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          required={false}
          maxLength={300}
          autoComplete="off"
          placeholder="You can add this later"
        />
      )}
      {profile?.address && <p className="text-base text-coal/70">Your {city} address stays saved.</p>}
    </Card>
  );
}

function Road({ from, to, km, food }: { from: string; to: string; km?: number; food?: string }) {
  return (
    <div className="relative h-44">
      <svg viewBox="0 0 400 176" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full">
        <path d="M0 118C70 88 120 104 200 112S330 92 400 112V176H0Z" fill="#e59a12" />
        <path d="M0 140H400V176H0Z" fill="#1d1410" />
        <path d="M0 158H400" stroke="#ffc72c" strokeWidth="4" strokeDasharray="22 18" />
      </svg>
      {km && <p className="absolute inset-x-0 top-3 text-center font-display text-2xl font-bold">{km} km</p>}
      {[from, to].map((name, i) => (
        <p key={i} className={`absolute top-13 ${i ? "right-3" : "left-3"} font-display text-base font-bold text-white`}>
          <span className={`absolute top-6 h-16 w-1.5 bg-coal ${i ? "right-5" : "left-5"}`} />
          <span className="relative block rounded-lg bg-coal px-3 py-1">{name}</span>
        </p>
      ))}
      <motion.svg
        viewBox="0 0 90 70"
        className="absolute bottom-3 left-0 w-24"
        initial={{ x: -110 }}
        animate={{ x: km ? [-110, 122, 110] : [-110, 126] }}
        transition={{ duration: 1.1, delay: 0.25, ease: "easeOut" }}
      >
        <g fill="none" stroke="#1d1410" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M20 54H46L58 34H68L74 54" stroke="#d9261c" strokeWidth="9" />
          <path d="M66 34L62 18H70" />
        </g>
        <rect x="8" y="22" width="28" height="24" rx="4" fill="#fffdf8" stroke="#1d1410" strokeWidth="4" />
        <circle cx="20" cy="58" r="9" fill="#fffdf8" stroke="#1d1410" strokeWidth="5" />
        <circle cx="74" cy="58" r="9" fill="#fffdf8" stroke="#1d1410" strokeWidth="5" />
      </motion.svg>
      {food && (
        <motion.div
          className="absolute right-3 bottom-4 size-18"
          initial={{ scale: 0, rotate: -40 }}
          animate={{ scale: 1, rotate: 0 }}
          transition={{ type: "spring", stiffness: 300, damping: 14, delay: 0.7 }}
        >
          <FoodArt food={food} uid="question" />
        </motion.div>
      )}
    </div>
  );
}

function Allow({ allergen, onClose }: { allergen: Extract<Question, { about: "allergen" }>["allergen"]; onClose: () => void }) {
  const allow = useTaste((s) => s.allow);
  const commit = useCommit();
  const name = ALLERGEN_LABEL[allergen];
  return (
    <Card
      title={`${name} wapas?`}
      picture={
        <div className="grid h-40 place-items-center">
          <div className="relative size-24">
            <AllergenIcon of={allergen} />
            <svg viewBox="0 0 40 40" className="absolute -inset-4">
              <motion.path
                d="M6 6L34 34"
                stroke="#d9261c"
                strokeWidth="4.5"
                strokeLinecap="round"
                initial={{ pathLength: 1 }}
                animate={{ pathLength: [1, 0.35, 1] }}
                transition={{ duration: 1.6, delay: 0.4, repeat: 1 }}
              />
            </svg>
          </div>
        </div>
      }
      yes={`Yes, allow ${name.toLowerCase()}`}
      no="No, keep it away"
      careful
      onClose={onClose}
      onYes={async () => {
        await commit({ leaving: { allergens: [allergen] } });
        allow(allergen);
      }}
    >
      <p>Genie keeps every dish with {name.toLowerCase()} away from you. Should it stop?</p>
    </Card>
  );
}

const NEW_FOOD: Record<Diet, string> = {
  jain: "",
  veg: "dishes that are not Jain",
  eggetarian: "dishes with egg",
  nonveg: "dishes with meat, fish and egg",
};

function Loosen({ to, onClose }: { to: Diet; onClose: () => void }) {
  const { setDiet, saved } = useTaste();
  const [diet] = useState(() => useTaste.getState().diet);
  const commit = useCommit();
  return (
    <Card
      title={`${DIET_LABEL[diet]} se ${DIET_LABEL[to]}?`}
      picture={
        <div className="flex h-36 items-center justify-center gap-6">
          <span className="size-14"><DietMark of={diet} /></span>
          <motion.svg viewBox="0 0 40 24" className="w-14" animate={{ x: [0, 8, 0] }} transition={{ duration: 0.9, repeat: 2 }}>
            <path d="M3 12H35M25 3L35 12L25 21" fill="none" stroke="#1d1410" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
          </motion.svg>
          <span className="size-20"><DietMark of={to} /></span>
        </div>
      }
      yes={`Yes, ${DIET_LABEL[to]} from now on`}
      no={`No, stay ${DIET_LABEL[diet]}`}
      onClose={onClose}
      onYes={async () => {
        await commit({ diet: to, leaving: { diet } });
        setDiet(to);
        saved({ avoid: [], diet: to });
      }}
    >
      <p>Genie will start to show you {NEW_FOOD[to]}.</p>
    </Card>
  );
}

function DropKey({ apiKey, onClose }: { apiKey: Extract<Question, { about: "key" }>["key"]; onClose: () => void }) {
  const client = useQueryClient();
  return (
    <Card
      title={`${apiKey.name} ko rokein?`}
      picture={
        <div className="grid h-32 place-items-center">
          <span className="rounded-xl bg-coal px-4 py-2 font-mono text-xl text-[#ffc72c]">…{apiKey.ending}</span>
        </div>
      }
      yes="Yes, remove this key"
      no="No, keep it"
      careful
      onClose={onClose}
      onYes={async () => {
        await removeKey(apiKey.id);
        await client.invalidateQueries({ queryKey: ["keys"] });
        client.invalidateQueries({ queryKey: ["history"] });
      }}
    >
      <p>It cannot order for you any more. To let it in again, you need a new key.</p>
    </Card>
  );
}
