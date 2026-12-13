import { Breadcrumb, BreadcrumbItem } from "@carbon/react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

export interface Crumb {
  label: string;
  to?: string;
}

export interface ContextItem {
  label: string;
  value: ReactNode;
}

interface Props {
  title: string;
  description?: ReactNode;
  /** Defaults to Home › title. Pass [] to hide (e.g. on the home page). */
  breadcrumbs?: Crumb[];
  /** Primary and secondary page actions (Carbon buttons). */
  actions?: ReactNode;
  /** Working context: program, process, period, model version, status… Only real values. */
  context?: ContextItem[];
}

/** Common top of every screen: breadcrumbs, title, description, actions and context. */
export default function PageHeader({ title, description, breadcrumbs, actions, context }: Props) {
  const { t } = useTranslation();
  const trail = breadcrumbs ?? [{ label: t("nav.home"), to: "/" }, { label: title }];
  return (
    <header className="cm-page-header">
      {trail.length > 0 && (
        <Breadcrumb aria-label={t("nav.breadcrumb")} noTrailingSlash>
          {trail.map((crumb) => (
            <BreadcrumbItem key={crumb.label} isCurrentPage={!crumb.to}>
              {crumb.to ? <Link to={crumb.to}>{crumb.label}</Link> : crumb.label}
            </BreadcrumbItem>
          ))}
        </Breadcrumb>
      )}
      <div className="cm-page-header__row">
        <h1 className="cm-page-header__title">{title}</h1>
        {actions && <div className="cm-page-header__actions">{actions}</div>}
      </div>
      {description && <p className="cm-page-header__description">{description}</p>}
      {context && context.length > 0 && (
        <dl className="cm-page-header__context">
          {context.map((item) => (
            <div key={item.label} className="cm-page-header__context-item">
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </header>
  );
}
