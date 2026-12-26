"use client";

import { AnimatePresence, motion } from "motion/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useQuestion } from "@/account/choices";
import { useNotice } from "@/account/notice";
import { Problem } from "@/account/sheet";
import { FoodArt } from "@/food/food-art";
import { ALLERGEN_LABEL, DIET_LABEL, type PlateDish } from "@/kitchen/api";
import { DietMark } from "@/kitchen/icons";
import { goOn } from "@/order/api";
import { clock, momentOf, useLive, useServerNow } from "@/order/live";
import { Face } from "@/party/face";
import { Friends } from "@/party/friends";
import { Split } from "@/party/split";
import { takeOut, type Cart, type Line } from "./api";
import { Tiffin } from "./tiffin";
import { asDish, useCart, useCartChange, useCartUi, usePutDish } from "./use-cart";

const settle = { type: "spring", stiffness: 380, damping: 26 } as const;

export function Panel() {
  const { open, setOpen } = useCartUi();
  const cart = useCart();
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open && !box.current?.open) box.current?.showModal();
    if (!open) box.current?.close();
  }, [open]);
  if (!cart) return null;
  return (
    <dialog
      ref={box}
      aria-label="Your dabba"
      onClose={() => setOpen(false)}
      onPointerDown={(e) => e.target === box.current && setOpen(false)}
      className="drawer"
    >
      {open && <Inside cart={cart} onClose={() => setOpen(false)} />}
    </dialog>
  );
}

function Inside({ cart, onClose }: { cart: Cart; onClose: () => void }) {
  const ask = useQuestion((s) => s.ask);
  // The line at the top of the page is behind this panel.
  const notice = useNotice((s) => s.notice);
  const { diet, avoid } = cart.only_this_order;
  const care = [diet && `${DIET_LABEL[diet]} only`, ...avoid.map((a) => `no ${ALLERGEN_LABEL[a].toLowerCase()}`)].filter(Boolean);
  return (
    <div className="flex h-full flex-col bg-[#ffc72c] text-coal">
      <header className="flex items-start justify-between gap-3 px-5 pt-4">
        <div>
          <h2 className="font-modak text-5xl leading-none">{cart.changing ? "Change it!" : "Dabba"}</h2>
          <p className="mt-0.5 font-display text-lg leading-tight font-semibold">{cart.restaurant?.name}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="focus-ring grid size-11 cursor-pointer place-items-center rounded-full bg-coal text-2xl leading-none text-white"
        >
          ×
        </button>
      </header>

      <div className="min-h-0 flex-1 overflow-x-clip overflow-y-auto px-5 pt-4 pb-5">
        {notice && (
          <div className="mb-3">
            <Problem>{notice.text}</Problem>
          </div>
        )}
        {care.length > 0 && (
          <p className="mb-3 w-fit rounded-xl bg-white px-3 py-1.5 font-display font-semibold">This order: {care.join(", ")}</p>
        )}
        {cart.changing && <TimeToChange orderId={cart.changing.order_id} />}
        {cart.lines.length === 0 && !cart.changing ? (
          <div className="grid h-full place-content-center justify-items-center gap-3 pb-10 text-center">
            <span className="block h-28 w-24">
              <Tiffin boxes={0} />
            </span>
            <p className="font-modak text-4xl leading-none">It is empty</p>
          </div>
        ) : (
          <>
            {cart.party && <Friends cart={cart} />}
            <Stack cart={cart} />
            <More cart={cart} />
            {cart.changing ? (
              <KeepIt orderId={cart.changing.order_id} onDone={onClose} />
            ) : (
              <button
                type="button"
                onClick={() => ask({ about: "empty_cart" })}
                className="focus-ring mx-auto mt-4 block min-h-11 cursor-pointer rounded-xl px-3 font-display font-semibold underline underline-offset-4"
              >
                Empty the dabba
              </button>
            )}
            {!cart.changing && !cart.party && <Friends cart={cart} />}
          </>
        )}
      </div>
      {(cart.lines.length > 0 || cart.changing) && <Foot cart={cart} />}
    </div>
  );
}

/** One steel box for each dish, held together by the clamps on both sides. */
function Stack({ cart }: { cart: Cart }) {
  return (
    <div className="relative">
      <svg viewBox="0 0 300 46" aria-hidden="true" className="mx-auto block w-[88%]">
        <path d="M96 30V18Q96 6 110 6H190Q204 6 204 18V30" fill="none" stroke="#1d1410" strokeWidth="9" strokeLinecap="round" />
        <path d="M4 46Q14 24 60 24H240Q286 24 296 46Z" fill="#cfd8db" />
        <path d="M22 40Q32 29 66 29H150" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
      </svg>
      <ul className="relative space-y-1.5">
        <AnimatePresence initial={false}>
          {cart.lines.map((line) => (
            <motion.li
              key={`${line.eater?.id}-${line.dish_id}`}
              layout
              initial={{ y: -70, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ x: 260, rotate: 8, opacity: 0 }}
              transition={settle}
            >
              <Box line={line} cart={cart} />
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
    </div>
  );
}

function Box({ line, cart }: { line: Line; cart: Cart }) {
  const put = usePutDish();
  const change = useCartChange();
  const tell = useNotice((s) => s.tell);
  const [leaving, setLeaving] = useState(false);
  const { eater } = line;
  const dish = asDish(line, cart);
  const set = (quantity: number) => void (eater ? takeFrom(eater.id) : put(dish, quantity));

  /** The dish of a friend fades at once and leaves when the server has agreed. */
  async function takeFrom(friend: string) {
    setLeaving(true);
    try {
      await change(takeOut(friend, line.dish_id));
    } catch {
      tell({ text: `${line.name} is still in the dabba. Try again` });
    }
    setLeaving(false);
  }

  const problem = line.problems[0];
  const why =
    problem &&
    {
      allergen: `Has ${problem.allergens.map((a) => ALLERGEN_LABEL[a].toLowerCase()).join(" and ")}`,
      diet: "Not in your diet",
      other_city: "In another city",
      closed: "Closed now",
    }[problem.reason];

  return (
    <div inert={leaving} className={`tier transition-opacity ${problem ? "tier-blocked" : ""} ${leaving ? "opacity-40" : ""}`}>
      <div className="flex items-center gap-3">
        <span className={`block size-16 shrink-0 drop-shadow-[2px_4px_0_#0003] ${problem ? "grayscale" : ""}`}>
          <FoodArt food={line.food} uid={`box-${eater?.id}-${line.dish_id}`} />
        </span>
        <div className="min-w-0 flex-1 font-display leading-tight">
          <p className={`text-lg leading-tight font-bold text-balance ${problem ? "line-through decoration-2" : ""}`}>{line.name}</p>
          {problem ? (
            <p className="font-bold text-[#a3190f]">{eater ? `Not safe for ${eater.name} any more` : why}</p>
          ) : (
            <p className="mt-0.5 flex items-center gap-1.5 font-semibold tabular-nums">
              <span className="size-4"><DietMark of={line.veg_type === "egg" ? "eggetarian" : line.veg_type} /></span>₹{line.price * line.quantity}
            </p>
          )}
          {eater && (
            <p className="mt-1 flex items-center gap-1.5 font-semibold">
              <Face name={eater.name} id={eater.id} small /> {eater.name}
            </p>
          )}
          {!eater && line.added_by !== "website" && <p className="text-sm font-semibold text-coal/70">Added by {line.added_by}</p>}
        </div>
        {problem ? (
          <button type="button" onClick={() => set(0)} className="focus-ring min-h-11 shrink-0 cursor-pointer rounded-full bg-[#b3231a] px-4 font-display font-semibold text-white">
            Take out
          </button>
        ) : eater ? (
          <span className="flex shrink-0 items-center gap-1 font-display text-xl font-bold tabular-nums">
            {line.quantity}×
            <button type="button" onClick={() => set(0)} aria-label={`Take out ${line.name} of ${eater.name}`} className="focus-ring grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none hover:bg-black/8">
              ×
            </button>
          </span>
        ) : (
          <Amount name={line.name} quantity={line.quantity} onChange={set} />
        )}
      </div>
      {line.instead.length > 0 && (
        <div className="mt-2">
          <p className="font-display font-semibold">Safe instead</p>
          <Offers dishes={line.instead} uid={`in-${line.dish_id}`} onPick={(d) => void put(d, line.quantity, { insteadOf: line.dish_id, leaving: cart.lines.length === 1 ? cart.restaurant?.id : undefined })} />
        </div>
      )}
    </div>
  );
}

export function Amount({ name, quantity, onChange }: { name: string; quantity: number; onChange: (quantity: number) => void }) {
  const button = "focus-ring grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none font-bold active:scale-90";
  return (
    <div className="flex shrink-0 items-center rounded-full bg-coal font-display text-white">
      <button type="button" onClick={() => onChange(quantity - 1)} aria-label={quantity === 1 ? `Take out ${name}` : `One ${name} less`} className={button}>
        −
      </button>
      <span aria-live="polite" className="min-w-6 text-center text-xl font-bold tabular-nums">{quantity}</span>
      <button type="button" onClick={() => onChange(quantity + 1)} aria-label={`One ${name} more`} className={button}>
        +
      </button>
    </div>
  );
}

/** Small round dishes to tap. */
export function Offers({ dishes, uid, onPick }: { dishes: PlateDish[]; uid: string; onPick: (dish: PlateDish) => void }) {
  return (
    <ul className="no-scrollbar -mx-1 flex gap-1 overflow-x-auto px-1 pt-1 pb-1">
      {dishes.map((d) => (
        <li key={d.id}>
          <motion.button
            type="button"
            onClick={() => onPick(d)}
            whileTap={{ scale: 0.92 }}
            className="focus-ring flex w-24 cursor-pointer flex-col items-center rounded-2xl p-1 text-center font-display text-sm leading-tight font-semibold"
          >
            <span className="relative block size-16">
              <FoodArt food={d.food} uid={`${uid}-${d.id}`} />
              <span className="absolute -right-1 -bottom-0.5 grid size-6 place-items-center rounded-full bg-coal pb-0.5 text-lg leading-none text-white">+</span>
            </span>
            <span className="mt-1 line-clamp-2">{d.name}</span>
            <span className="font-bold tabular-nums">₹{d.price}</span>
          </motion.button>
        </li>
      ))}
    </ul>
  );
}

function More({ cart }: { cart: Cart }) {
  const put = usePutDish();
  if (!cart.more.length) return null;
  return (
    <section className="mt-6">
      <h3 className="font-display text-xl font-bold">Anything else?</h3>
      <Offers dishes={cart.more} uid="more" onPick={(d) => void put(d, 1)} />
    </section>
  );
}

/** The kitchen waits this long. Then it starts with the order as it was. */
function TimeToChange({ orderId }: { orderId: string }) {
  const order = useLive((s) => s.orders.find((o) => o.id === orderId));
  const now = useServerNow(!!order);
  if (!order) return null;
  const left = momentOf(order, now).secondsToChange;
  return (
    <p className={`mb-4 flex items-center justify-between rounded-2xl px-4 py-2.5 font-display text-lg leading-tight font-semibold text-white ${left < 60 ? "bg-[#b3231a]" : "bg-coal"}`}>
      The kitchen waits
      <span className="text-3xl leading-none font-bold tabular-nums">{clock(left)}</span>
    </p>
  );
}

function KeepIt({ orderId, onDone }: { orderId: string; onDone: () => void }) {
  const client = useQueryClient();
  const tell = useNotice((s) => s.tell);
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          useLive.getState().update(await goOn(orderId));
          onDone();
        } catch {
          tell({ text: "That did not work. Your order goes on as it was" });
        }
        void client.invalidateQueries({ queryKey: ["cart"] });
        setBusy(false);
      }}
      className="focus-ring mx-auto mt-4 block min-h-11 cursor-pointer rounded-xl px-3 font-display font-semibold underline underline-offset-4"
    >
      Keep my order as it was
    </button>
  );
}

function Foot({ cart }: { cart: Cart }) {
  const { total, budget, over_budget_by: over, minutes, changing } = cart;
  const more = changing ? total - changing.paid : 0;
  const setBill = useCartUi((s) => s.setBill);
  return (
    <footer className="cart-foot bg-coal px-5 pt-4 pb-5 font-display text-white">
      <div className="flex items-end justify-between gap-4">
        <p className="text-5xl leading-none font-bold tabular-nums">₹{total}</p>
        {minutes !== null && <p className="text-2xl leading-none font-bold tabular-nums">{minutes} min</p>}
      </div>
      <Split lines={cart.lines} />
      {changing && cart.lines.length > 0 && (
        <p className="mt-2 flex justify-between text-lg font-semibold tabular-nums">
          <span className="text-white/75">₹{changing.paid} paid</span>
          <span className="text-[#ffc72c]">{more > 0 ? `₹${more} more` : more < 0 ? `₹${-more} back` : "Same price"}</span>
        </p>
      )}
      {budget !== null && (
        <>
          <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-white/20">
            <motion.div
              className="h-full rounded-full"
              initial={false}
              animate={{ width: `${Math.min(100, (total / budget) * 100)}%`, backgroundColor: over ? "#ff5b4a" : "#ffc72c" }}
              transition={settle}
            />
          </div>
          <p className={`mt-1.5 font-semibold tabular-nums ${over ? "text-[#ff9d92]" : "text-white/75"}`}>
            {over ? `₹${over} over your ₹${budget} budget` : `₹${budget - total} left of ₹${budget}`}
          </p>
        </>
      )}
      <button
        type="button"
        onClick={() => setBill(true)}
        disabled={!cart.can_order}
        className="focus-ring mt-4 min-h-13 w-full cursor-pointer rounded-full bg-[#ffc72c] px-6 text-lg font-bold text-coal transition-transform active:scale-[.97] disabled:cursor-default disabled:bg-white/20 disabled:text-white"
      >
        {!cart.lines.length ? "Choose a dish" : !cart.can_order ? "First fix the red box" : changing ? "See the new bill" : "See the bill"}
      </button>
    </footer>
  );
}
