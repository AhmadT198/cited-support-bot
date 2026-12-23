"use client";
import { useSyncExternalStore } from "react";
import { current, setBox, watch, type Step } from "@/lib/robot";

/** Cloudflare draws its box in here. Hidden unless the visitor has to tick it. */
export function RobotCheck() {
  const step = useSyncExternalStore(watch, current, (): Step => "idle");
  return (
    <div className={step === "tick" ? "robot" : "robot away"} role="status">
      <div className="glass">
        {step === "tick" && <p>One quick step: please tick the box.</p>}
        <div className="robot-box" ref={setBox} />
      </div>
    </div>
  );
}
