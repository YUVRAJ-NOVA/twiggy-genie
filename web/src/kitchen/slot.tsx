"use client";

import { type MotionValue, motion, useAnimate, useReducedMotion, useTransform } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { FoodArt } from "@/food/food-art";
import type { PlateDish } from "./api";
import { Lid } from "./icons";

/** One bowl on the thali. When its dish changes, a lid claps down, and lifts on the new dish. */
export function Slot({
  index,
  dish,
  angle,
  onPick,
}: {
  index: number;
  dish: PlateDish | null | undefined; // undefined: still cooking. null: nothing safe for this bowl.
  angle: MotionValue<number>;
  onPick: (dish: PlateDish) => void;
}) {
  const [onPlate, setOnPlate] = useState<PlateDish | null | undefined>(undefined);
  const [lid, animate] = useAnimate<HTMLDivElement>();
  const turn = useRef(0);
  const calm = useReducedMotion();
  const upright = useTransform(angle, (a) => -a);
  const wanted = dish?.id;
  // The same dish can get a new delivery time without a change of plates.
  const shown = onPlate && onPlate.id === wanted ? dish : onPlate;

  useEffect(() => {
    if (dish === undefined) return;
    const mine = ++turn.current;
    const wait = calm ? 0 : index * 0.07;
    void (async () => {
      await animate(
        lid.current,
        { scale: 1, opacity: 1, rotate: 0 },
        { type: "spring", stiffness: 700, damping: 26, delay: wait },
      );
      if (mine !== turn.current) return;
      setOnPlate(dish);
      await animate(
        lid.current,
        { scale: calm ? 1 : 1.5, opacity: 0, rotate: calm ? 0 : 40 },
        { duration: 0.32, delay: 0.1, ease: "easeIn" },
      );
    })();
    // Only a different dish should move the lid.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, dish === undefined, dish === null]);

  const place = index * 60 - 90;
  return (
    <div
      className="absolute top-1/2 left-1/2 size-[29%]"
      style={{
        transform: `translate(-50%, -50%) rotate(${place}deg) translateX(114%) rotate(${-place}deg)`,
      }}
    >
      <motion.div style={{ rotate: upright }} className="relative size-full">
        <span className="absolute inset-0 translate-x-[3%] translate-y-[6%] rounded-full bg-[#7f8c91]/60" />
        {shown ? (
          <motion.button
            type="button"
            onClick={() => onPick(shown)}
            aria-label={`${shown.name}, ${shown.price} rupees, ${shown.minutes} minutes`}
            className="focus-ring absolute inset-0 cursor-pointer rounded-full"
            whileHover={{ scale: 1.13, rotate: 5 }}
            whileTap={{ scale: 0.94 }}
            transition={{ type: "spring", stiffness: 420, damping: 16 }}
          >
            <FoodArt food={shown.food} uid={`s${index}`} />
            <span className="absolute -bottom-[7%] left-1/2 -translate-x-1/2 rounded-md bg-white px-1.5 text-[clamp(11px,2.7cqw,1.07rem)] leading-[1.5] font-bold text-coal tabular-nums shadow-[1px_2px_0_#0003]">
              ₹{shown.price}
            </span>
          </motion.button>
        ) : (
          <span className="absolute inset-0 rounded-full border-[5px] border-[#dfe5e7] bg-[#9aa7ac]" />
        )}
        <div ref={lid} className="pointer-events-none absolute -inset-[4%]">
          <Lid />
        </div>
      </motion.div>
    </div>
  );
}
