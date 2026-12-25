"use client";

import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { Card } from "@/account/card";
import { useCartUi } from "@/cart/use-cart";
import { TipOver } from "@/cart/questions";
import { cancelOrder, holdOrder, type Order } from "./api";
import { useLive } from "./live";

function MoneyBack() {
  return (
    <div className="relative grid h-40 place-items-center overflow-hidden">
      {[0, 1, 2, 3, 4].map((i) => (
        <motion.span
          key={i}
          className="absolute grid size-16 place-items-center rounded-full border-4 border-[#c07f0a] bg-[#ffe08a] font-display text-3xl font-bold"
          initial={{ y: -150, x: (i - 2) * 58, rotate: -60 }}
          animate={{ y: [-150, 34 - (i % 2) * 26, 26 - (i % 2) * 26], rotate: i * 9 - 18 }}
          transition={{ duration: 0.6, delay: 0.15 + i * 0.09, ease: "easeIn" }}
        >
          ₹
        </motion.span>
      ))}
    </div>
  );
}

export function CancelOrder({ order, onClose }: { order: Order; onClose: () => void }) {
  const client = useQueryClient();
  return (
    <Card
      title="Cancel the order?"
      picture={<MoneyBack />}
      yes="Yes, cancel it"
      no="No, keep it"
      careful
      onClose={onClose}
      onYes={async () => {
        useLive.getState().update(await cancelOrder(order.id));
        void client.invalidateQueries({ queryKey: ["cart"] });
        void client.invalidateQueries({ queryKey: ["orders"] });
      }}
    >
      <p>
        <b className="font-semibold">₹{order.total}</b> comes back to you.
      </p>
    </Card>
  );
}

/** Someone is already choosing dishes for another order. */
export function HoldAnyway({ order, onClose }: { order: Order; onClose: () => void }) {
  const client = useQueryClient();
  return (
    <Card
      title="Empty your dabba?"
      picture={<TipOver />}
      yes="Yes, change my order"
      no="No, keep my dabba"
      careful
      onClose={onClose}
      onYes={async () => {
        useLive.getState().update(await holdOrder(order.id, true));
        await client.invalidateQueries({ queryKey: ["cart"] });
        useLive.getState().track(null);
        useCartUi.getState().setOpen(true);
      }}
    >
      <p>Your dabba has dishes for another order. To change this one, they are taken out.</p>
    </Card>
  );
}
