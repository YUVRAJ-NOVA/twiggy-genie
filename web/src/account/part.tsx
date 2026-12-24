import type { ReactNode } from "react";

export function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="font-display text-3xl leading-tight font-bold sm:text-4xl">{title}</h2>
      <div className="mt-4">{children}</div>
    </section>
  );
}
