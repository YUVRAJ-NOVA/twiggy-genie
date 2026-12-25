"use client";

import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Card } from "@/account/card";
import type { Question } from "@/account/choices";
import { Sheet } from "@/account/sheet";
import { FoodArt } from "@/food/food-art";
import { emptyCart } from "./api";
import { Offers } from "./panel";
import { Tiffin } from "./tiffin";
import { useCart, useCartUi, usePutDish } from "./use-cart";

/** The dabba tips over and everything falls out. */
export function TipOver() {
  const foods = useCart()?.lines.slice(0, 3).map((l) => l.food) ?? [];
  return (
    <div className="relative h-40 overflow-hidden">
      <motion.span
        className="absolute bottom-4 left-10 h-28 w-22 origin-bottom-right"
        initial={{ rotate: 0 }}
        animate={{ rotate: [0, -8, 58] }}
        transition={{ duration: 0.7, delay: 0.35, ease: "easeIn" }}
      >
        <Tiffin boxes={3} />
      </motion.span>
      {foods.map((food, i) => (
        <motion.span
          key={food}
          className="absolute bottom-3 left-44 size-14"
          initial={{ x: -50, y: -40, scale: 0 }}
          animate={{ x: i * 52, y: 0, scale: 1, rotate: 200 + i * 60 }}
          transition={{ type: "spring", stiffness: 160, damping: 16, delay: 0.95 + i * 0.08 }}
        >
          <FoodArt food={food} uid={`tip-${i}`} />
        </motion.span>
      ))}
    </div>
  );
}

export function NewCart({ question, onClose }: { question: Extract<Question, { about: "new_cart" }>; onClose: () => void }) {
  const { dish, quantity, from } = question;
  const put = usePutDish();
  return (
    <Card
      title="New dabba?"
      picture={<TipOver />}
      yes="Yes, start a new one"
      no="No, keep my dabba"
      careful
      onClose={onClose}
      onYes={async () => void (await put(dish, quantity, { leaving: from.id }))}
    >
      <p>
        One order comes from one restaurant. Your dishes from <b className="font-semibold">{from.name}</b> make room for {dish.name}.
      </p>
    </Card>
  );
}

export function EmptyCart({ onClose }: { onClose: () => void }) {
  const client = useQueryClient();
  return (
    <Card
      title="Empty your dabba?"
      picture={<TipOver />}
      yes="Yes, empty it"
      no="No, keep it"
      careful
      onClose={onClose}
      onYes={async () => {
        await emptyCart();
        useCartUi.getState().setOpen(false);
        await client.invalidateQueries({ queryKey: ["cart"] });
      }}
    >
      <p>Every dish is taken out of your dabba.</p>
    </Card>
  );
}

/** The server said no. It always says why, and offers what is safe. */
export function NotForYou({ question, onClose }: { question: Extract<Question, { about: "refused" }>; onClose: () => void }) {
  const { refusal, dish, insteadOf } = question;
  const put = usePutDish();
  return (
    <Sheet label="Not in your dabba" onClose={onClose}>
      <h2 className="pr-10 font-modak text-4xl leading-none">Not this one!</h2>
      <p className="mt-3 text-lg leading-snug">{refusal.detail}</p>
      {refusal.instead.length > 0 && (
        <div className="mt-4">
          <p className="font-display text-lg font-semibold">Safe instead</p>
          <Offers
            dishes={refusal.instead}
            uid={`no-${dish.id}`}
            onPick={(d) => {
              onClose();
              void put(d, 1, { insteadOf });
            }}
          />
        </div>
      )}
    </Sheet>
  );
}
