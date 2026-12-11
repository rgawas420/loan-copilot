import { useEffect } from "react";

// Phones (760px and below): an "On this page" link bar becomes a sticky tab bar (marketplaceMobilePages.css).
// The hook marks the section in view with aria-current, keeps that tab visible in the sideways-scrolling strip and
// drives the ‹ › buttons. Above 760px it does nothing, so desktop pages are unchanged.
// The nav holds the links inside an element with data-tabs, plus <TabArrows /> after it.

const PHONE = "(max-width: 760px)";
// slide the strip unless the user asked for less motion
const motion = () => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

export function TabArrows() {
  // pointer convenience only: keyboard and screen-reader users move through the links themselves
  return <>
    <button type="button" className="mp-tab-arrow" data-tab-scroll="-1" tabIndex={-1} aria-hidden="true">‹</button>
    <button type="button" className="mp-tab-arrow" data-tab-scroll="1" tabIndex={-1} aria-hidden="true">›</button>
  </>;
}

export function useSectionTabs(navRef) {
  useEffect(() => {
    const nav = navRef.current;
    if (!nav) return undefined;
    const media = window.matchMedia(PHONE);
    let stop = null;

    function start() {
      const strip = nav.querySelector("[data-tabs]");
      const links = [...strip.querySelectorAll('a[href^="#"]')]
        .map((link) => ({ link, target: document.getElementById(link.hash.slice(1)) }))
        .filter(({ target }) => target);
      let active = null;
      let frame = 0;

      function edges() {
        nav.dataset.atStart = String(strip.scrollLeft <= 2);
        nav.dataset.atEnd = String(strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 2);
      }
      function mark(link) {
        if (link === active) return;
        active?.removeAttribute("aria-current");
        active = link;
        if (!link) return;
        link.setAttribute("aria-current", "true");
        const left = link.offsetLeft - strip.offsetLeft;
        if (left < strip.scrollLeft || left + link.offsetWidth > strip.scrollLeft + strip.clientWidth) {
          strip.scrollTo({ left: Math.max(0, left - 24), behavior: motion() });
        }
      }
      function update() {
        frame = 0;
        // the section whose top has passed the bottom of the tab bar (plus a little) is the current one
        // at the very bottom of the page the last sections can never reach that line: take the last one in view
        const atBottom = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 4;
        const line = atBottom ? window.innerHeight - 80 : nav.getBoundingClientRect().bottom + 24;
        let current = null;
        for (const { link, target } of links) if (target.getBoundingClientRect().top <= line) current = link;
        mark(current);
      }
      const onScroll = () => { if (!frame) frame = requestAnimationFrame(update); };
      function onArrow(event) {
        const button = event.target.closest("[data-tab-scroll]");
        if (button) strip.scrollBy({ left: Number(button.dataset.tabScroll) * strip.clientWidth * 0.7, behavior: motion() });
      }

      window.addEventListener("scroll", onScroll, { passive: true });
      window.addEventListener("resize", onScroll);
      strip.addEventListener("scroll", edges, { passive: true });
      nav.addEventListener("click", onArrow);
      edges();
      update();
      return () => {
        cancelAnimationFrame(frame);
        window.removeEventListener("scroll", onScroll);
        window.removeEventListener("resize", onScroll);
        strip.removeEventListener("scroll", edges);
        nav.removeEventListener("click", onArrow);
        mark(null);
        delete nav.dataset.atStart;
        delete nav.dataset.atEnd;
      };
    }

    function apply() {
      stop?.();
      stop = media.matches ? start() : null;
    }
    apply();
    media.addEventListener?.("change", apply);
    return () => {
      media.removeEventListener?.("change", apply);
      stop?.();
    };
  }, [navRef]);
}
