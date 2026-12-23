"use client";

import { animate, motion, useMotionValue, useReducedMotion, useSpring } from "motion/react";
import { type PointerEvent, useRef } from "react";
import type { PlateDish } from "./api";
import { Lamp } from "./icons";
import { Slot } from "./slot";

export function Thali({
  slots,
  onPick,
  onSurprise,
}: {
  slots: (PlateDish | null | undefined)[];
  onPick: (dish: PlateDish) => void;
  onSurprise: () => void;
}) {
  const plate = useRef<HTMLDivElement>(null);
  const angle = useMotionValue(0);
  const tiltX = useSpring(0, { stiffness: 120, damping: 14 });
  const tiltY = useSpring(0, { stiffness: 120, damping: 14 });
  const calm = useReducedMotion();
  const drag = useRef({ on: false, moved: false, last: 0, speed: 0, time: 0 });

  const where = (e: PointerEvent) => {
    const box = plate.current!.getBoundingClientRect();
    const x = e.clientX - (box.left + box.width / 2);
    const y = e.clientY - (box.top + box.height / 2);
    return { x: x / box.width, y: y / box.height, deg: (Math.atan2(y, x) * 180) / Math.PI };
  };

  function down(e: PointerEvent) {
    angle.stop();
    drag.current = { on: true, moved: false, last: where(e).deg, speed: 0, time: e.timeStamp };
  }

  function move(e: PointerEvent) {
    const { x, y, deg } = where(e);
    if (e.pointerType === "mouse" && !calm) {
      tiltX.set(-y * 9);
      tiltY.set(x * 9);
    }
    const d = drag.current;
    if (!d.on) return;
    const step = ((deg - d.last + 540) % 360) - 180;
    if (!d.moved && Math.abs(step) < 3) return;
    if (!d.moved) {
      d.moved = true;
      plate.current!.setPointerCapture(e.pointerId);
    }
    d.speed = (step / Math.max(e.timeStamp - d.time, 8)) * 1000;
    d.last = deg;
    d.time = e.timeStamp;
    angle.set(angle.get() + step);
  }

  function up(e: PointerEvent) {
    const d = drag.current;
    if (d.on && d.moved && !calm && e.timeStamp - d.time < 80) {
      animate(angle, angle.get(), { type: "inertia", velocity: d.speed, timeConstant: 420 });
    }
    d.on = false;
  }

  function leave() {
    tiltX.set(0);
    tiltY.set(0);
  }

  return (
    <div className="@container relative aspect-square w-full [perspective:1100px]">
      <motion.div
        ref={plate}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onPointerLeave={leave}
        // A drag must not also open the dish under the finger.
        onClickCapture={(e) => {
          if (drag.current.moved) e.stopPropagation();
          drag.current.moved = false;
        }}
        initial={{ scale: 0.7, y: 80 }}
        animate={{ scale: 1, y: 0 }}
        transition={{ type: "spring", stiffness: 90, damping: 13 }}
        style={{ rotateX: tiltX, rotateY: tiltY }}
        className="absolute inset-0 cursor-grab touch-pan-y rounded-full select-none active:cursor-grabbing"
      >
        <span className="absolute inset-0 translate-x-[1.5%] translate-y-[3.5%] rounded-full bg-heat-deep" />
        <span className="steel absolute inset-0 rounded-full" />
        <span className="absolute inset-[2.2%] rounded-full border-[0.9cqw] border-[#aab6ba]/70" />
        <span className="absolute inset-[4%] rounded-full border border-white/80" />

        <motion.div style={{ rotate: angle }} className="absolute inset-0">
          {slots.map((dish, i) => (
            <Slot key={i} index={i} dish={dish} angle={angle} onPick={onPick} />
          ))}
        </motion.div>

        <motion.button
          type="button"
          onClick={() => {
            if (!calm) {
              animate(angle, angle.get() + 420, { type: "spring", stiffness: 34, damping: 11 });
            }
            onSurprise();
          }}
          aria-label="Surprise me with six new dishes"
          whileHover={{ scale: 1.08, rotate: -6 }}
          whileTap={{ scale: 0.88 }}
          transition={{ type: "spring", stiffness: 400, damping: 14 }}
          className="focus-ring absolute top-[38%] left-[38%] size-[24%] cursor-pointer rounded-full bg-[#f6b51b] p-[4.4%] shadow-[0.5cqw_1.2cqw_0_#8a5a08] ring-[0.8cqw] ring-[#ffd766]"
        >
          <Lamp />
        </motion.button>
      </motion.div>
    </div>
  );
}
