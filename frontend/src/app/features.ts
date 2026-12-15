import {
  Catalog,
  Certificate,
  ChartLineData,
  DataTable,
  DocumentMultiple_01,
  DocumentTasks,
  Education,
  Enterprise,
  Events,
  Growth,
  Notification,
  Rule,
  Scales,
  Settings,
  Task,
  TaskApproved,
} from "@carbon/icons-react";
import { lazy } from "react";
import type { ComponentType, LazyExoticComponent } from "react";

/** Navigation groups, in display order. Labels: common namespace `nav.groups.<group>`. */
export const NAV_GROUPS = [
  "institution",
  "quality",
  "academic",
  "reference",
  "administration",
] as const;
export type NavGroup = (typeof NAV_GROUPS)[number];

export interface FeatureDefinition {
  /** Backend module code: a disabled module is hidden and its route is blocked. */
  moduleCode: string;
  path: string;
  /** Translation key (common namespace) for the navigation label. */
  labelKey: string;
  /**
   * Permission needed to see the feature; the backend enforces it independently. Omitted for
   * personal features (my work, notifications) that every signed-in user has.
   */
  permission?: string;
  /** Side-navigation group and Carbon icon. */
  group: NavGroup;
  icon: ComponentType;
  Component: LazyExoticComponent<ComponentType>;
  /** Routed but not listed in the side navigation (reached from the header or links). */
  hidden?: boolean;
  /** Only superusers (the operator) see and open it, whatever their permissions. */
  superuserOnly?: boolean;
}

/** What a user's access must answer to decide whether a feature is offered. */
interface FeatureAccess {
  isModuleEnabled: (code: string) => boolean;
  can: (permission: string) => boolean;
  isSuperuser: boolean;
}

/** True when the feature's module is enabled and the user may open it (the backend enforces the
 * same rules). */
export function isFeatureAvailable(feature: FeatureDefinition, access: FeatureAccess): boolean {
  return (
    access.isModuleEnabled(feature.moduleCode) &&
    (!feature.superuserOnly || access.isSuperuser) &&
    (feature.permission === undefined || access.can(feature.permission))
  );
}

const administration = () => import("@/features/administration/AdministrationPage");

// Each feature is its own chunk. Register a new module's screens here (see docs/MODULES.md).
export const FEATURES: FeatureDefinition[] = [
  {
    moduleCode: "workspace",
    path: "my-work",
    labelKey: "nav.myWork",
    group: "quality",
    icon: Task,
    Component: lazy(() => import("@/features/workspace/MyWorkPage")),
  },
  {
    moduleCode: "notifications",
    path: "notifications",
    labelKey: "nav.notifications",
    group: "quality",
    icon: Notification,
    hidden: true,
    Component: lazy(() => import("@/features/notifications/NotificationsPage")),
  },
  {
    // Foundational: the organization module cannot be disabled, so this is always available
    // (subject to permissions); functional modules only consume what is configured here.
    moduleCode: "organization",
    path: "institution",
    labelKey: "nav.institution",
    permission: "organization.view_organizationalunit",
    group: "institution",
    icon: Enterprise,
    Component: lazy(() => import("@/features/organization/InstitutionPage")),
  },
  {
    moduleCode: "regulatory_framework",
    path: "regulatory",
    labelKey: "nav.regulatory",
    permission: "regulatory_framework.view_frameworkversion",
    group: "reference",
    icon: Rule,
    Component: lazy(() => import("@/features/regulatory/RegulatoryPage")),
  },
  {
    moduleCode: "indicators",
    path: "indicators",
    labelKey: "nav.indicators",
    permission: "indicators.view_indicatordefinition",
    group: "quality",
    icon: ChartLineData,
    Component: lazy(() => import("@/features/indicators/IndicatorsPage")),
  },
  {
    moduleCode: "quality_processes",
    path: "quality",
    labelKey: "nav.quality",
    permission: "quality_processes.view_qualityprocess",
    group: "quality",
    icon: Certificate,
    Component: lazy(() => import("@/features/quality/QualityPage")),
  },
  {
    moduleCode: "quality_processes",
    path: "quality-work",
    labelKey: "nav.qualityWork",
    permission: "quality_processes.view_qualityprocess",
    group: "quality",
    icon: TaskApproved,
    Component: lazy(() => import("@/features/quality/QualityWorkPage")),
  },
  {
    moduleCode: "governance",
    path: "governance",
    labelKey: "nav.governance",
    permission: "governance.view_meeting",
    group: "quality",
    icon: Events,
    Component: lazy(() => import("@/features/governance/GovernancePage")),
  },
  {
    moduleCode: "evidence",
    path: "evidence",
    labelKey: "nav.evidence",
    permission: "evidence.view_evidenceitem",
    group: "quality",
    icon: DocumentMultiple_01,
    Component: lazy(() => import("@/features/evidence/EvidencePage")),
  },
  {
    moduleCode: "evidence",
    path: "evidence-requests",
    labelKey: "nav.evidenceRequests",
    permission: "evidence.view_evidencerequest",
    group: "quality",
    icon: DocumentTasks,
    Component: lazy(() => import("@/features/evidence/EvidenceRequestsPage")),
  },
  {
    moduleCode: "master_tables",
    path: "master-tables",
    labelKey: "nav.masterTables",
    permission: "master_tables.view_mastertabledefinition",
    group: "quality",
    icon: DataTable,
    Component: lazy(() => import("@/features/master-tables/MasterTablesPage")),
  },
  {
    moduleCode: "evaluation_engine",
    path: "evaluation",
    labelKey: "nav.evaluation",
    permission: "evaluation_engine.view_evaluation",
    group: "quality",
    icon: Scales,
    Component: lazy(() => import("@/features/evaluation-engine/EvaluationPage")),
  },
  {
    moduleCode: "curriculum",
    path: "curriculum",
    labelKey: "nav.curriculum",
    permission: "curriculum.view_academicprogram",
    group: "academic",
    icon: Education,
    Component: lazy(() => import("@/features/curriculum/CurriculumPage")),
  },
  {
    moduleCode: "learning_outcomes",
    path: "learning-outcomes",
    labelKey: "nav.outcomes",
    permission: "learning_outcomes.view_learningoutcome",
    group: "academic",
    icon: Catalog,
    Component: lazy(() => import("@/features/learning-outcomes/LearningOutcomesPage")),
  },
  {
    moduleCode: "improvement_plans",
    path: "improvement-plans",
    labelKey: "nav.improvement",
    permission: "improvement_plans.view_improvementplan",
    group: "quality",
    icon: Growth,
    Component: lazy(() => import("@/features/improvement-plans/ImprovementPage")),
  },
  // Administration: each section is its own page under /administration/<section>.
  {
    moduleCode: "identity",
    path: "administration/authentication",
    labelKey: "nav.admin.authentication",
    superuserOnly: true,
    group: "administration",
    icon: Settings,
    Component: lazy(() => import("@/features/administration/AuthenticationPage")),
  },
  {
    moduleCode: "module_registry",
    path: "administration/modules",
    labelKey: "nav.admin.modules",
    permission: "module_registry.view_modulestate",
    group: "administration",
    icon: Settings,
    Component: lazy(() => administration().then((m) => ({ default: m.ModulesPage }))),
  },
  {
    moduleCode: "access_control",
    path: "administration/users",
    labelKey: "nav.admin.users",
    permission: "identity.view_user",
    group: "administration",
    icon: Settings,
    Component: lazy(() => administration().then((m) => ({ default: m.UsersPage }))),
  },
  {
    moduleCode: "access_control",
    path: "administration/roles",
    labelKey: "nav.admin.roles",
    permission: "access_control.view_role",
    group: "administration",
    icon: Settings,
    Component: lazy(() => administration().then((m) => ({ default: m.RolesPage }))),
  },
  {
    moduleCode: "audit",
    path: "administration/audit",
    labelKey: "nav.admin.audit",
    permission: "audit.view_auditrecord",
    group: "administration",
    icon: Settings,
    Component: lazy(() => administration().then((m) => ({ default: m.AuditPage }))),
  },
  {
    // "/administration" itself opens the first section the user may see.
    moduleCode: "module_registry",
    path: "administration",
    labelKey: "nav.groups.administration",
    group: "administration",
    icon: Settings,
    hidden: true,
    Component: lazy(administration),
  },
];
