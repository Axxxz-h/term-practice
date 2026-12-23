"use client";

import { mountOptics } from "./refraction";
import { useEffect } from "react";

const PULL_LIMIT = 6;

/**
 * Global pointer engine for liquid-glass controls:
 * - tracks the pointer inside buttons to drive the specular highlight
 * - lets a pressed button follow (pull) the pointer a little, then springs back
 * - drops a melting droplet from the press point
 */
export function GlassEngine() {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const cleanupOptics = mountOptics();
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const fine = window.matchMedia("(pointer: fine)").matches;

    const setSpotlight = (node: HTMLElement, clientX: number, clientY: number) => {
      const rect = node.getBoundingClientRect();
      node.style.setProperty("--mx", `${clientX - rect.left}px`);
      node.style.setProperty("--my", `${clientY - rect.top}px`);
    };

    const findControl = (target: EventTarget | null): HTMLElement | null => {
      if (!(target instanceof Element)) return null;
      return target.closest<HTMLElement>("button, [data-liquid]");
    };

    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const node = findControl(event.target);
      if (reduce) return;
      if (node) setSpotlight(node, event.clientX, event.clientY);
      const pane = event.target instanceof Element ? event.target.closest<HTMLElement>(".lens,.workspace-bar") : null;
      if (pane) setSpotlight(pane, event.clientX, event.clientY);
    };

    let pull: { el: HTMLElement; startX: number; startY: number; pointerId: number } | null = null;

    const onPointerDown = (event: PointerEvent) => {
      if (reduce || event.button !== 0) return;
      const node = findControl(event.target);
      if (!node || node.tagName !== "BUTTON") return;
      const button = node as HTMLButtonElement;
      if (button.disabled || button.getAttribute("aria-disabled") === "true") return;

      setSpotlight(button, event.clientX, event.clientY);
      button.classList.add("is-pressing");

      // Droplet that melts into the glass from the press point.
      const rect = button.getBoundingClientRect();
      const drop = document.createElement("span");
      drop.className = "glass-drop";
      drop.setAttribute("aria-hidden", "true");
      drop.style.left = `${event.clientX - rect.left}px`;
      drop.style.top = `${event.clientY - rect.top}px`;
      button.appendChild(drop);
      window.setTimeout(() => drop.remove(), 700);

      pull = { el: button, startX: event.clientX, startY: event.clientY, pointerId: event.pointerId };
    };

    const onPullMove = (event: PointerEvent) => {
      if (!fine || !pull || event.pointerId !== pull.pointerId) return;
      const dx = Math.max(-PULL_LIMIT, Math.min(PULL_LIMIT, event.clientX - pull.startX));
      const dy = Math.max(-PULL_LIMIT, Math.min(PULL_LIMIT, event.clientY - pull.startY));
      pull.el.style.setProperty("--pull-x", `${dx}px`);
      pull.el.style.setProperty("--pull-y", `${dy}px`);
      pull.el.style.setProperty("--pull-stretch", `${1 + Math.min(Math.hypot(dx, dy) / 90, 0.05)}`);
    };

    const release = (event: Event) => {
      if (!pull) return;
      if ("pointerId" in event && (event as PointerEvent).pointerId !== pull.pointerId) return;
      const el = pull.el;
      el.classList.remove("is-pressing");
      el.style.setProperty("--pull-x", "0px");
      el.style.setProperty("--pull-y", "0px");
      el.style.setProperty("--pull-stretch", "1");
      pull = null;
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        document.querySelectorAll("button.is-pressing").forEach((node) => node.classList.remove("is-pressing"));
      }
    };

    document.addEventListener("pointermove", onPointerMove, { passive: true });
    document.addEventListener("pointermove", onPullMove, { passive: true });
    document.addEventListener("pointerdown", onPointerDown, { passive: true });
    window.addEventListener("pointerup", release, { passive: true });
    window.addEventListener("pointercancel", release, { passive: true });
    window.addEventListener("blur", release);
    window.addEventListener("keydown", onKeyDown);

    return () => {
      cleanupOptics();
      document.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("pointermove", onPullMove);
      document.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      window.removeEventListener("blur", release);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  return null;
}