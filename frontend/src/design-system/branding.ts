/**
 * Institutional branding on top of the CurMan theme. An institution's primary colour replaces the
 * brand tokens only when white text on it meets WCAG 2.2 AA (4.5:1); otherwise CurMan's own
 * colour stays, so configuration can never make buttons or links unreadable.
 */
const BRAND_TOKENS = [
  "--cds-button-primary",
  "--cds-button-tertiary",
  "--cds-interactive",
  "--cds-link-primary",
  "--cds-background-brand",
  "--cds-icon-interactive",
];
const HOVER_TOKENS = ["--cds-button-primary-hover", "--cds-button-tertiary-hover"];

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** Relative luminance of a #rrggbb colour, or null when the value is not one. */
export function luminance(hex: string): number | null {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex.trim());
  if (!match) return null;
  const [r, g, b] = match.slice(1).map((part) => channel(parseInt(part, 16)));
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
}

/** Contrast ratio of white text on the colour (1–21), or null for invalid colours. */
export function contrastWithWhite(hex: string): number | null {
  const l = luminance(hex);
  return l === null ? null : 1.05 / (l + 0.05);
}

/** Applies the colour if it is accessible; returns whether it was applied. */
export function applyInstitutionColor(
  hex: string | null | undefined,
  root = document.documentElement,
): boolean {
  for (const token of [...BRAND_TOKENS, ...HOVER_TOKENS]) root.style.removeProperty(token);
  if (!hex) return false;
  const ratio = contrastWithWhite(hex);
  if (ratio === null || ratio < 4.5) return false;
  for (const token of BRAND_TOKENS) root.style.setProperty(token, hex);
  for (const token of HOVER_TOKENS) {
    root.style.setProperty(token, `color-mix(in srgb, ${hex} 82%, #000000)`);
  }
  return true;
}
