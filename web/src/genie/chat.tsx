"use client";

import { useChat } from "@ai-sdk/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { DefaultChatTransport } from "ai";
import { AnimatePresence, motion } from "motion/react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { useProfile } from "@/account/profile-keeper";
import { SignIn, WhatIEat } from "@/account/sign-in";
import { auth } from "@/auth/client";
import { FoodArt } from "@/food/food-art";
import { useTaste } from "@/kitchen/store";
import { costSchema, dataOf, dataSchemas, type GenieMessage, getConversation, getHello, type Idea, type RightNow, type Said, textOf } from "./api";
import { Scooter } from "@/order/scooter";
import { Changed, FormCard, PageCard, Restaurants } from "./account";
import { withoutSounds } from "./ear/pauses";
import { MagicLamp } from "./lamp";
import { ForNow } from "./now";
import { Ask, Bill, Dishes, OrderCard, Steps } from "./parts";
import { useGenie } from "./store";
import { aloud, listenFor, MicIcon, TalkBar } from "./talk";
import { useCanTalk, useVoice } from "./voice";

type Wish = { said: Said; shown: string };

export function GenieChat() {
  const { open, setOpen } = useGenie();
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open && !box.current?.open) box.current?.showModal();
    if (!open) box.current?.close();
  }, [open]);
  return (
    <dialog
      ref={box}
      aria-label="Genie"
      // A sheet that opens inside, such as the one for a password, may close without Genie.
      onClose={(e) => e.target === box.current && setOpen(false)}
      onPointerDown={(e) => e.target === box.current && setOpen(false)}
      className="drawer genie-drawer"
    >
      {open && <Room onClose={() => setOpen(false)} />}
    </dialog>
  );
}

/** Loads the conversation, and finds out who is talking before the first wish is sent. */
function Room({ onClose }: { onClose: () => void }) {
  const session = auth.useSession();
  const id = session.data?.user.id;
  const { data: profile } = useProfile();
  const [waiting, setWaiting] = useState<Wish | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  // Kept here, so words typed while the conversation loads are still there afterwards.
  const draft = useState("");
  const known = !!id && !!profile?.allergens;
  const talk = useQuery({ queryKey: ["genie", id], enabled: known, queryFn: getConversation, gcTime: 0, staleTime: Infinity });
  const { city, diet } = useTaste();
  const hello = useQuery({ queryKey: ["hello", city, diet], enabled: !known, queryFn: () => getHello(city, diet), staleTime: 60_000 });

  if (known && talk.data) {
    return <Talk key={id} before={talk.data.messages} hello={talk.data.hello} now={talk.data.now} starters={talk.data.starters} first={waiting} draft={draft} onClose={onClose} />;
  }
  return (
    <>
      <Frame onClose={onClose} busy={known && !talk.isError}>
        <Hello
          hello={hello.data?.hello}
          now={known ? null : hello.data?.now}
          starters={known ? [] : (hello.data?.starters ?? [])}
          onSay={(said, shown) => {
            setWaiting({ said, shown });
            setSigningIn(!id);
          }}
        />
        {talk.isError && (
          <button type="button" onClick={() => talk.refetch()} className="focus-ring mx-auto min-h-11 cursor-pointer rounded-xl px-3 font-display font-semibold underline underline-offset-4">
            The kitchen is not answering. Try again
          </button>
        )}
      </Frame>
      <Composer
        draft={draft}
        busy={known}
        onSay={(text) => {
          setWaiting({ said: { text }, shown: text });
          setSigningIn(!id);
        }}
      />
      {signingIn && (
        <SignIn
          onClose={async () => {
            if (!(await auth.getSession()).data) setWaiting(null);
            setSigningIn(false);
          }}
        />
      )}
      {waiting && !signingIn && id && profile && !profile.allergens && <WhatIEat onDone={() => undefined} />}
    </>
  );
}

const transport = new DefaultChatTransport<GenieMessage>({
  api: "/api/chat",
  // Only what is new. The server has the conversation and never believes a copy from the browser.
  prepareSendMessagesRequest: ({ body }) => ({ body: body ?? {} }),
});

type Draft = [string, (text: string) => void];

function Talk({ before, hello, now, starters, first, draft, onClose }: { before: GenieMessage[]; hello: string; now: RightNow | null; starters: Idea[]; first: Wish | null; draft: Draft; onClose: () => void }) {
  const client = useQueryClient();
  const fresh = useRef(false);
  const voice = useVoice((words, early) => say({ text: words, early }, withoutSounds(words), true));
  const { messages, sendMessage, setMessages, status, error, clearError } = useChat<GenieMessage>({
    messages: before,
    transport,
    dataPartSchemas: dataSchemas,
    messageMetadataSchema: costSchema,
    onError: () => voice.stop(),
    onFinish: ({ message }) => {
      // Someone who has to type a password or look at a page needs their eyes.
      if (dataOf(message, "page")?.page === "password") voice.stop();
      else voice.answer(aloud(message), listenFor(message));
      for (const what of ["cart", "orders", "me", "keys", "apps", "history"]) void client.invalidateQueries({ queryKey: [what] });
    },
  });
  const busy = status === "submitted" || status === "streaming";
  const last = messages.at(-1);

  function say(said: Said, shown: string, spoken = false) {
    if (busy) return;
    if (!spoken) voice.tapped();
    clearError();
    void sendMessage({ text: shown }, { body: { ...said, start_new: fresh.current } });
    fresh.current = false;
  }

  useEffect(() => {
    if (!first) return;
    // The wish that was typed before signing in. A moment later, because React may set this
    // component up twice, and only the second chat lives on.
    const send = setTimeout(() => say(first.said, first.shown));
    return () => clearTimeout(send);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <Frame
        onClose={onClose}
        busy={busy}
        moved={messages.length}
        onNew={
          messages.length > 0 && !busy
            ? () => {
                fresh.current = true;
                clearError();
                setMessages([]);
              }
            : undefined
        }
      >
        {messages.length === 0 ? (
          <Hello hello={hello} now={now} starters={starters} onSay={say} />
        ) : (
          <div role="log" aria-label="Conversation" className="space-y-5">
            {messages.map((m, i) => (
              <Message key={m.id} message={m} secret={!!messages[i + 1] && !!dataOf(messages[i + 1], "hidden")} live={m === last && !busy} onSay={say} />
            ))}
            {status === "submitted" && <Thinking />}
            {error && (
              <p role="alert" className="rounded-2xl bg-[#b3231a] px-4 py-3 font-display font-semibold">
                {whatWentWrong(error)}
              </p>
            )}
            {last?.role === "assistant" && !busy && <Next message={last} onSay={(text) => say({ text }, text)} />}
          </div>
        )}
      </Frame>
      {voice.problem && (
        <p role="alert" className="mx-4 mb-1 rounded-2xl bg-[#b3231a] px-4 py-2 font-display font-semibold">
          {voice.problem}
        </p>
      )}
      {voice.phase === "off" ? <Composer draft={draft} busy={busy} onSay={(text) => say({ text }, text)} onTalk={voice.start} /> : <TalkBar voice={voice} />}
    </>
  );
}

function whatWentWrong(error: Error): string {
  try {
    const { detail } = JSON.parse(error.message);
    if (typeof detail === "string") return detail;
  } catch {
    // Not an answer of ours, for example no internet.
  }
  return "Genie could not answer. Nothing was ordered. Try again.";
}

/** The night around the lamp, with everything that was said. */
function Frame({ children, busy = false, moved, onClose, onNew }: { children: React.ReactNode; busy?: boolean; moved?: number; onClose: () => void; onNew?: () => void }) {
  const scroll = useRef<HTMLDivElement>(null);
  const inside = useRef<HTMLDivElement>(null);
  // Follows the newest words, unless the person scrolled up to read.
  const follow = useRef(true);
  useEffect(() => {
    const box = scroll.current;
    if (!box || !inside.current) return;
    let before = 0;
    const down = () => follow.current && box.scrollTo({ top: box.scrollHeight });
    const look = () => {
      if (box.scrollTop < before - 2) follow.current = false;
      if (box.scrollHeight - box.scrollTop - box.clientHeight < 40) follow.current = true;
      before = box.scrollTop;
    };
    const watch = new ResizeObserver(down);
    watch.observe(inside.current);
    watch.observe(box);
    box.addEventListener("scroll", look, { passive: true });
    return () => {
      watch.disconnect();
      box.removeEventListener("scroll", look);
    };
  }, []);
  useEffect(() => {
    follow.current = true;
    scroll.current?.scrollTo({ top: scroll.current.scrollHeight });
  }, [moved]);
  return (
    <>
      <header className="flex items-center gap-3 px-4 pt-4 pb-2">
        <span className="block h-12 w-13">
          <MagicLamp busy={busy} />
        </span>
        <h2 className="flex-1 font-modak text-4xl leading-none text-[#ffc72c]">Genie</h2>
        {onNew && (
          <button type="button" onClick={onNew} className="focus-ring min-h-11 cursor-pointer rounded-full bg-white/15 px-4 font-display font-semibold">
            New
          </button>
        )}
        <button type="button" onClick={onClose} aria-label="Close" className="focus-ring grid size-11 cursor-pointer place-items-center rounded-full bg-white/15 text-2xl leading-none">
          ×
        </button>
      </header>
      <div ref={scroll} className="no-scrollbar flex min-h-0 flex-1 flex-col overflow-x-clip overflow-y-auto px-4 pt-3">
        <div ref={inside} className="flex min-h-full shrink-0 flex-col pb-4">
          {children}
        </div>
      </div>
    </>
  );
}

function Hello({ hello, now, starters, onSay }: { hello?: string; now?: RightNow | null; starters: Idea[]; onSay: (said: Said, shown: string) => void }) {
  return (
    <div className="m-auto grid w-full justify-items-center py-4 text-center">
      <motion.span className={`block ${now ? "w-32" : "w-48"}`} initial={{ y: 60, scale: 0.6, opacity: 0 }} animate={{ y: 0, scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 160, damping: 13 }}>
        <MagicLamp />
      </motion.span>
      <p className={`min-h-12 font-modak text-5xl leading-none text-balance ${now ? "mt-3" : "mt-5"}`}>{hello}</p>
      {now && <ForNow now={now} onPick={() => onSay({ dish_id: now.dish.id }, now.dish.name)} />}
      <ul className="mt-3 flex w-full flex-col gap-2">
        {starters.map((s, i) => (
          <motion.li key={s.text} initial={{ y: 30, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ type: "spring", stiffness: 300, damping: 22, delay: 0.15 + i * 0.07 }}>
            <button type="button" onClick={() => onSay({ text: s.text }, s.text)} className="focus-ring flex min-h-15 w-full cursor-pointer items-center gap-3 rounded-2xl border-2 border-[#ffc72c]/60 px-3 py-1 text-left font-display text-lg font-semibold transition-colors hover:bg-[#ffc72c] hover:text-coal active:scale-[.98]">
              <span className="block size-12 shrink-0">{s.food ? <FoodArt food={s.food} uid={`idea-${i}`} /> : <Rider />}</span>
              {s.text}
            </button>
          </motion.li>
        ))}
      </ul>
    </div>
  );
}

const Rider = () => (
  <svg viewBox="0 0 90 70" aria-hidden="true" className="size-full">
    <Scooter line="#fffdf8" />
  </svg>
);

const LONG = 4000;

function Thinking() {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLong(true), LONG);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p role="status" className="flex items-center gap-1.5 py-1">
      <span className="sr-only">Genie is thinking</span>
      {[0, 1, 2].map((n) => (
        <motion.span key={n} className="size-3 rounded-full bg-[#ffc72c]" animate={{ y: [0, -8, 0] }} transition={{ duration: 0.7, delay: n * 0.12, repeat: Infinity }} />
      ))}
      {long && (
        <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="ml-2 font-display text-lg text-white/75">
          Thinking…
        </motion.span>
      )}
    </p>
  );
}

function Message({ message, secret, live, onSay }: { message: GenieMessage; secret: boolean; live: boolean; onSay: (said: Said, shown: string) => void }) {
  const text = textOf(message);
  if (message.role === "user") {
    return (
      <motion.p initial={{ scale: 0.8, opacity: 0, x: 40 }} animate={{ scale: 1, opacity: 1, x: 0 }} transition={{ type: "spring", stiffness: 420, damping: 28 }} className="ml-auto w-fit max-w-[85%] origin-right rounded-3xl rounded-br-md bg-[#ffc72c] px-4 py-2.5 font-display text-lg leading-snug font-semibold break-words text-coal">
        {secret ? "••••••" : text}
      </motion.p>
    );
  }
  const steps = dataOf(message, "steps");
  const dishes = dataOf(message, "dishes");
  const bill = dataOf(message, "bill");
  const ask = dataOf(message, "ask");
  const order = dataOf(message, "order");
  const change = dataOf(message, "change");
  const form = dataOf(message, "form");
  const page = dataOf(message, "page")?.page;
  const restaurants = dataOf(message, "restaurants");
  const shared = { uid: message.id, live, onSay };
  return (
    <div className="space-y-3">
      {steps && <Steps steps={steps} cost={message.metadata} />}
      {text && <p className="font-display text-xl leading-snug font-medium text-pretty break-words">{text}</p>}
      {change && <Changed {...change} />}
      {dishes && <Dishes cards={dishes} {...shared} />}
      {bill && <Bill bill={bill} busy={false} {...shared} />}
      {form && <FormCard key={form.id} form={form} {...shared} />}
      {restaurants && <Restaurants places={restaurants} {...shared} />}
      {page && <PageCard page={page} {...shared} />}
      {ask && <Ask ask={ask} language={dataOf(message, "language") ?? "en"} {...shared} />}
      {order && <OrderCard orderId={order.order_id} />}
    </div>
  );
}

/** The most likely next words, one tap away. */
function Next({ message, onSay }: { message: GenieMessage; onSay: (text: string) => void }) {
  const ideas = dataOf(message, "next") ?? (dataOf(message, "bill")
    ? ["Make it two", "Something cheaper", "Less spicy"]
    : dataOf(message, "dishes")
      ? ["Cheaper", "Faster", "Something else"]
      : dataOf(message, "order")
        ? ["Where is my order?"]
        : []);
  return (
    <AnimatePresence>
      {ideas.length > 0 && (
        <motion.ul initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-wrap gap-2">
          {ideas.map((i) => (
            <li key={i}>
              <button type="button" onClick={() => onSay(i)} className="focus-ring min-h-11 cursor-pointer rounded-full bg-white/15 px-4 font-display font-semibold transition-colors hover:bg-white/25">
                {i}
              </button>
            </li>
          ))}
        </motion.ul>
      )}
    </AnimatePresence>
  );
}

function Composer({ draft: [text, setText], busy, onSay, onTalk }: { draft: Draft; busy: boolean; onSay: (text: string) => void; onTalk?: () => void }) {
  const canTalk = useCanTalk();
  const box = useRef<HTMLTextAreaElement>(null);
  // On a phone the keyboard would cover the first ideas.
  useEffect(() => {
    if (window.matchMedia("(pointer: fine)").matches) box.current?.focus();
  }, []);
  const ready = !!text.trim() && !busy;
  function send() {
    if (!ready) return;
    onSay(text.trim());
    setText("");
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
      className="flex items-end gap-2 px-4 pt-1 pb-[max(1rem,env(safe-area-inset-bottom))]"
    >
      <textarea
        ref={box}
        value={text}
        rows={1}
        maxLength={500}
        aria-label="Tell Genie what you want"
        placeholder="What are you craving?"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e: KeyboardEvent) => {
          if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
          e.preventDefault();
          send();
        }}
        className="focus-ring no-scrollbar field-sizing-content max-h-32 min-h-13 flex-1 resize-none rounded-3xl bg-white px-5 py-3 font-display text-lg leading-snug font-medium text-coal placeholder:text-coal/60"
      />
      {onTalk && canTalk && !text.trim() ? (
        <motion.button key="talk" type="button" disabled={busy} onClick={onTalk} aria-label="Talk to Genie" whileTap={{ scale: 0.88 }} initial={{ scale: 0.6 }} animate={{ scale: 1 }} className="focus-ring grid size-13 shrink-0 cursor-pointer place-items-center rounded-full bg-[#ffc72c] text-coal disabled:opacity-40">
          <MicIcon />
        </motion.button>
      ) : (
      <motion.button key="send" type="submit" disabled={!ready} aria-label="Send" whileTap={{ scale: 0.88 }} className="focus-ring grid size-13 shrink-0 cursor-pointer place-items-center rounded-full bg-[#ffc72c] text-coal transition-opacity disabled:cursor-default disabled:opacity-40">
        <svg viewBox="0 0 24 24" aria-hidden="true" className="size-7">
          <path d="M12 20V5M5 11.5L12 4.5L19 11.5" stroke="currentColor" strokeWidth="3.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </motion.button>
      )}
    </form>
  );
}
