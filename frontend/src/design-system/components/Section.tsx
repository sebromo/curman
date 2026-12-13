import type { ReactNode } from "react";
import { useId } from "react";

interface Props {
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  /** Heading level inside the page (default 2). */
  level?: 2 | 3;
  className?: string;
}

/** A titled block of a page, with optional description and actions. */
export default function Section({
  title,
  description,
  actions,
  children,
  level = 2,
  className,
}: Props) {
  const id = useId();
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <section className={["cm-section", className].filter(Boolean).join(" ")} aria-labelledby={id}>
      <div className="cm-section__header">
        <Heading id={id}>{title}</Heading>
        {actions && <div className="cm-actions">{actions}</div>}
      </div>
      {description && <p className="cm-section__description">{description}</p>}
      {children}
    </section>
  );
}
