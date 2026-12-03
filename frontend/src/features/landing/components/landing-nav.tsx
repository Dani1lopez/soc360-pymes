import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { SOURCE_URL } from "../lib/landing-content";
import { StickerMark } from "./sticker-mark";

const MENU_ID = "lp-nav-links";

export function LandingNav() {
  const [open, setOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const close = () => setOpen(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      menuButton.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <header className="lp-nav" data-menu-open={open}>
      <a href="#inicio" className="lp-brand">
        <StickerMark size={26} />
        <span>
          SOC360 <span className="lp-brand-sub">PyMEs</span>
        </span>
      </a>
      <button
        ref={menuButton}
        type="button"
        className="lp-nav-menu"
        aria-expanded={open}
        aria-controls={MENU_ID}
        onClick={() => setOpen((value) => !value)}
      >
        Menú
      </button>
      <nav id={MENU_ID} aria-label="Secciones" className="lp-nav-links">
        <a href="#como-funciona" onClick={close}>
          Cómo funciona
        </a>
        <a href="#que-incluye" onClick={close}>
          Qué incluye
        </a>
        <a href="#planes" onClick={close}>
          Planes
        </a>
        <a href={SOURCE_URL} rel="noreferrer" onClick={close}>
          Código
        </a>
      </nav>
      <Link to="/login" className="lp-nav-login">
        Entrar
      </Link>
    </header>
  );
}
