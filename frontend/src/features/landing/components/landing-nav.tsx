import { Link } from "@tanstack/react-router";
import { SOURCE_URL } from "../lib/landing-content";
import { StickerMark } from "./sticker-mark";

export function LandingNav() {
  return (
    <header className="lp-nav">
      <a href="#inicio" className="lp-brand">
        <StickerMark size={26} />
        <span>
          SOC360 <span className="lp-brand-sub">PyMEs</span>
        </span>
      </a>
      <nav aria-label="Secciones" className="lp-nav-links">
        <a href="#como-funciona">Cómo funciona</a>
        <a href="#que-incluye">Qué incluye</a>
        <a href="#planes">Planes</a>
        <a href={SOURCE_URL} rel="noreferrer">
          Código
        </a>
      </nav>
      <Link to="/login" className="lp-nav-login">
        Entrar
      </Link>
    </header>
  );
}
