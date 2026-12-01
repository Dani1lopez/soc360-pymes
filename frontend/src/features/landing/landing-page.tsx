import "@fontsource-variable/archivo/wdth.css";
import "@fontsource/azeret-mono/400.css";
import "@fontsource/azeret-mono/600.css";
import "./landing.css";
import { LandingHero } from "./components/landing-hero";
import { LandingNav } from "./components/landing-nav";
import {
  Closing,
  HowItWorks,
  LandingFooter,
  Plans,
  WhatsIncluded,
  WhyTrust,
} from "./components/landing-sections";

/** The public landing: one inspection, from the first viewport to the demo. */
export function LandingPage() {
  return (
    <div className="landing">
      <a className="lp-skip" href="#contenido">
        Saltar al contenido
      </a>
      <LandingNav />
      <main id="contenido">
        <LandingHero />
        <HowItWorks />
        <WhatsIncluded />
        <WhyTrust />
        <Plans />
        <Closing />
      </main>
      <LandingFooter />
    </div>
  );
}
