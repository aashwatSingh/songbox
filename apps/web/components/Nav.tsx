"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";

export interface NavLink {
  href: string;
  label: string;
  current?: boolean;
  /** Phones have room for two links, so only these stay. */
  keep?: boolean;
}

/** The floating pill. It fades out while you scroll down and comes back when you scroll up. */
export function Nav({
  home,
  links,
  children,
}: {
  home: string;
  links: NavLink[];
  children?: ReactNode;
}) {
  const barRef = useRef<HTMLElement | null>(null);
  const [hidden, setHidden] = useState(false);

  useEffect(() => {
    let lastY = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      const moved = y - lastY;
      if (y < 160 || moved < -8) setHidden(false);
      else if (moved > 8 && !barRef.current?.contains(document.activeElement)) setHidden(true);
      if (y < 160 || Math.abs(moved) > 8) lastY = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      ref={barRef}
      className={hidden ? "bar is-hidden" : "bar"}
      onFocus={() => setHidden(false)}
    >
      <nav aria-label="Main">
        <Link className="wordmark" href={home}>
          SongBox
        </Link>
        {links.map((link) => (
          <Link
            key={link.href}
            className="nav-link"
            href={link.href}
            data-keep={link.keep || undefined}
            aria-current={link.current ? "page" : undefined}
          >
            {link.label}
          </Link>
        ))}
        {children}
      </nav>
    </header>
  );
}

/** The nav for signed-in pages. */
export function AppNav({
  current,
  children,
}: {
  current?: "library" | "review";
  children?: ReactNode;
}) {
  return (
    <Nav
      home="/tracks"
      links={[
        { href: "/tracks", label: "Library", keep: true, current: current === "library" },
        { href: "/review", label: "On hold", keep: true, current: current === "review" },
      ]}
    >
      {children}
    </Nav>
  );
}
