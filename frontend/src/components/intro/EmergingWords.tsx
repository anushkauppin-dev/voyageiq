import type { CSSProperties, ReactNode } from 'react';

/** Wave layer a word rises from behind (see OceanWaves `between`). */
export type WordSlot = 1 | 2 | 3;

interface Word {
  text: string;
  slot: WordSlot;
  side: 'left' | 'right';
  /** Distance from the left/right edge of the screen. */
  inset: string;
  /** Height above the bottom of the tide, just above the wave line in front of the slot. */
  bottom: string;
  color: string;
  delay: number; // seconds from the start of the intro
}

/*
 * Six resting spots (three each side, clear of the ship in the centre). The
 * first six words take one spot each; the last three reuse a spot only after
 * its first word has faded (word animation: 1.3 s), so no two words overlap.
 */
const WORDS: Word[] = [
  { text: 'NAVIGATION', slot: 1, side: 'left', inset: '5%', bottom: '58%', color: 'var(--color-navy)', delay: 2.2 },
  { text: 'WAYPOINT', slot: 2, side: 'right', inset: '6%', bottom: '41%', color: 'var(--color-navy)', delay: 2.35 },
  { text: 'MARITIME', slot: 2, side: 'left', inset: '7%', bottom: '41%', color: 'var(--color-sunset-ink)', delay: 2.5 },
  { text: 'CHARTING', slot: 1, side: 'right', inset: '5%', bottom: '58%', color: 'var(--color-sunset-ink)', delay: 2.65 },
  { text: 'CURRENTS', slot: 3, side: 'left', inset: '6%', bottom: '25%', color: '#ffffff', delay: 2.8 },
  { text: 'ROUTING', slot: 3, side: 'right', inset: '7%', bottom: '25%', color: 'var(--color-sunset)', delay: 2.95 },
  { text: 'EXPLORATION', slot: 1, side: 'left', inset: '5%', bottom: '58%', color: 'var(--color-slateblue)', delay: 3.5 },
  { text: 'DESTINATION', slot: 2, side: 'right', inset: '6%', bottom: '41%', color: 'var(--color-navy)', delay: 3.65 },
  { text: 'OPEN WATERS', slot: 1, side: 'right', inset: '5%', bottom: '58%', color: 'var(--color-navy)', delay: 3.95 },
];

/** The words that rise from behind the wave layer in front of `slot`. */
export function emergingWords(slot: WordSlot): ReactNode {
  return WORDS.filter((w) => w.slot === slot).map((w) => (
    <span
      key={w.text}
      className="viq-word absolute whitespace-nowrap font-serif font-semibold"
      style={
        {
          [w.side]: w.inset,
          bottom: w.bottom,
          color: w.color,
          fontSize: 'clamp(0.85rem, 1.9vw, 1.6rem)',
          animationDelay: `${w.delay}s`,
        } as CSSProperties
      }
    >
      {w.text}
    </span>
  ));
}
