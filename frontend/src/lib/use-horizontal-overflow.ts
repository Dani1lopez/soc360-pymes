import { useCallback, useEffect, useRef, useState } from "react";

export type HorizontalOverflow = { start: boolean; end: boolean };

type ScrollBox = Pick<HTMLElement, "scrollLeft" | "scrollWidth" | "clientWidth">;

/** Tolerancia en píxeles para el redondeo subpíxel del navegador. */
const EPSILON = 1;

/** Qué lados de un contenedor desplazable esconden contenido. */
export function measureOverflow(box: ScrollBox): HorizontalOverflow {
  const max = box.scrollWidth - box.clientWidth;
  if (max <= EPSILON) return { start: false, end: false };
  return { start: box.scrollLeft > EPSILON, end: box.scrollLeft < max - EPSILON };
}

/**
 * Sigue si el elemento esconde contenido a izquierda o derecha. Se recalcula al
 * desplazar y cuando cambia el tamaño del contenedor o de su contenido.
 */
export function useHorizontalOverflow<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [overflow, setOverflow] = useState<HorizontalOverflow>({ start: false, end: false });

  const update = useCallback(() => {
    const element = ref.current;
    if (element === null) return;
    const next = measureOverflow(element);
    setOverflow((current) =>
      current.start === next.start && current.end === next.end ? current : next,
    );
  }, []);

  useEffect(() => {
    const element = ref.current;
    if (element === null) return;
    update();
    element.addEventListener("scroll", update, { passive: true });
    const observer = new ResizeObserver(update);
    observer.observe(element);
    if (element.firstElementChild !== null) observer.observe(element.firstElementChild);
    return () => {
      element.removeEventListener("scroll", update);
      observer.disconnect();
    };
  }, [update]);

  return { ref, overflow };
}
