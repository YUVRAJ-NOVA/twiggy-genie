"use client";

import { useEffect, useRef, type ReactNode } from "react";

/** A kitchen ticket that slides in. Used for everything that asks a question. */
export function Sheet({ label, onClose, children }: { label: string; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = box.current;
    if (!dialog || dialog.open) return;
    dialog.showModal();
    // The browser would choose the close button. A question wants its safe answer instead.
    dialog.querySelector<HTMLElement>("[data-focus]")?.focus();
  }, []);
  return (
    <dialog
      ref={box}
      aria-label={label}
      onClose={onClose}
      onPointerDown={(e) => e.target === box.current && box.current.close()}
      className="ticket-dialog"
    >
      <div className="ticket no-scrollbar relative max-h-[calc(100dvh-1rem)] overflow-x-clip overflow-y-auto px-6 pt-7 font-sans">
        <button
          type="button"
          onClick={() => box.current?.close()}
          aria-label="Close"
          className="focus-ring absolute top-3 right-3 grid size-11 cursor-pointer place-items-center rounded-full text-2xl leading-none hover:bg-black/5"
        >
          ×
        </button>
        {children}
      </div>
    </dialog>
  );
}

export function BigButton({ busy, children, ...rest }: React.ComponentProps<"button"> & { busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      disabled={busy || rest.disabled}
      className="focus-ring min-h-13 w-full cursor-pointer rounded-full bg-coal px-6 font-display text-lg font-semibold text-white transition-transform active:scale-[.97] disabled:cursor-wait disabled:opacity-60"
    >
      {children}
    </button>
  );
}

export function Field({ label, ...rest }: React.ComponentProps<"input"> & { label: string }) {
  return (
    <label className="block">
      <span className="font-display font-semibold">{label}</span>
      <input
        required
        {...rest}
        className="focus-ring mt-1 h-13 w-full rounded-2xl border-2 border-[#d8d2c8] bg-white px-4 text-lg text-coal placeholder:text-coal/50 focus:border-coal"
      />
    </label>
  );
}

export function Problem({ children }: { children: ReactNode }) {
  return children ? (
    <p role="alert" className="rounded-xl bg-[#fde8e5] px-4 py-2.5 font-semibold text-[#a3190f]">
      {children}
    </p>
  ) : null;
}
