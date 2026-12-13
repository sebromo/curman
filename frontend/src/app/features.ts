import {
  Catalog,
  Certificate,
  ChartLineData,
  DocumentMultiple_01,
  Education,
  Enterprise,
  Growth,
  Rule,
  Scales,
  Settings,
} from "@carbon/icons-react";
import { lazy } from "react";
import type { ComponentType, LazyExoticComponent } from "react";

/** Navigation groups, in display order. Labels: common namespace `nav.groups.<group>`. */
export const NAV_GROUPS = ["quality", "academic", "reference", "administration"] as const;
export type NavGroup = (typeof NAV_GROUPS)[number];

export interface FeatureDefinition {
  /** Backend module code: a disabled module is hidden and its route is blocked. */
  moduleCode: string;
  path: string;
  /** Translation key (common namespace) for the navigation label. */
  labelKey: string;
  /** Permission needed to see the feature; the backend enforces it independently. */
  permission: string;
  /** Side-navigation group and Carbon icon. */
  group: NavGroup;
  icon: ComponentType;
  Component: LazyExoticComponent<ComponentType>;
}

// Each feature is its own chunk. Register a new module's screens here (see docs/MODULES.md).
export const FEATURES: FeatureDefinition[] = [
  {
    moduleCode: "organization",
    path: "organization",
    labelKey: "nav.organization",
    permission: "organization.view_organizationalunit",
    group: "administration",
    icon: Enterprise,
    Component: lazy(() => import("@/features/organization/OrganizationPage")),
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
    moduleCode: "evidence",
    path: "evidence",
    labelKey: "nav.evidence",
    permission: "evidence.view_evidenceitem",
    group: "quality",
    icon: DocumentMultiple_01,
    Component: lazy(() => import("@/features/evidence/EvidencePage")),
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
  {
    moduleCode: "module_registry",
    path: "administration",
    labelKey: "nav.administration",
    permission: "module_registry.view_modulestate",
    group: "administration",
    icon: Settings,
    Component: lazy(() => import("@/features/administration/AdministrationPage")),
  },
];
