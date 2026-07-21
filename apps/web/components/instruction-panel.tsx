"use client";

import type { InstructionSnapshot } from "@rubricflow/types";
import { useState } from "react";

export function InstructionPanel({
  instructions,
  rubricId,
}: {
  instructions: InstructionSnapshot;
  rubricId: string;
}) {
  const storageKey = `rubricflow:instructions-collapsed:${rubricId}`;
  const [collapsed, setCollapsed] = useState(
    () => typeof window !== "undefined" && window.localStorage.getItem(storageKey) === "true",
  );

  function toggle() {
    setCollapsed((value) => {
      window.localStorage.setItem(storageKey, String(!value));
      return !value;
    });
  }

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/60" aria-labelledby="instruction-title">
      <header className="flex items-center justify-between px-5 py-4">
        <h2 className="font-semibold" id="instruction-title">
          {instructions.title || "Instructions"}
        </h2>
        <button className="text-sm text-sky-400 hover:underline" onClick={toggle} type="button">
          {collapsed ? "Expand" : "Collapse"}
        </button>
      </header>
      {!collapsed ? (
        <div className="space-y-4 border-t border-slate-800 px-5 py-4 text-sm leading-6 text-slate-300">
          {instructions.formatted_text ? <p className="whitespace-pre-wrap">{instructions.formatted_text}</p> : null}
          {instructions.rejection_guidance ? (
            <div>
              <h3 className="font-medium text-slate-100">Rejection guidance</h3>
              <p className="mt-1 whitespace-pre-wrap">{instructions.rejection_guidance}</p>
            </div>
          ) : null}
          {instructions.playback_notes ? (
            <div>
              <h3 className="font-medium text-slate-100">Playback notes</h3>
              <p className="mt-1 whitespace-pre-wrap">{instructions.playback_notes}</p>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
