import { lazy } from "react";
import type { ComponentType, LazyExoticComponent } from "react";

export interface FeatureDefinition {
  /** Backend module code: a disabled module is hidden and its route is blocked. */
  moduleCode: string;
  path: string;
  /** Translation key (common namespace) for the navigation label. */
  labelKey: string;
  /** Permission needed to see the feature; the backend enforces it independently. */
  permission: string;
  Component: LazyExoticComponent<ComponentType>;
}

// Each feature is its own chunk. Register a new module's screens here (see docs/MODULES.md).
export const FEATURES: FeatureDefinition[] = [
  {
    moduleCode: "organization",
    path: "organization",
    labelKey: "nav.organization",
    permission: "organization.view_organizationalunit",
    Component: lazy(() => import("@/features/organization/OrganizationPage")),
  },
  {
    moduleCode: "regulatory_framework",
    path: "regulatory",
    labelKey: "nav.regulatory",
    permission: "regulatory_framework.view_frameworkversion",
    Component: lazy(() => import("@/features/regulatory/RegulatoryPage")),
  },
  {
    moduleCode: "indicators",
    path: "indicators",
    labelKey: "nav.indicators",
    permission: "indicators.view_indicatordefinition",
    Component: lazy(() => import("@/features/indicators/IndicatorsPage")),
  },
  {
    moduleCode: "quality_processes",
    path: "quality",
    labelKey: "nav.quality",
    permission: "quality_processes.view_qualityprocess",
    Component: lazy(() => import("@/features/quality/QualityPage")),
  },
  {
    moduleCode: "evidence",
    path: "evidence",
    labelKey: "nav.evidence",
    permission: "evidence.view_evidenceitem",
    Component: lazy(() => import("@/features/evidence/EvidencePage")),
  },
  {
    moduleCode: "evaluation_engine",
    path: "evaluation",
    labelKey: "nav.evaluation",
    permission: "evaluation_engine.view_evaluation",
    Component: lazy(() => import("@/features/evaluation-engine/EvaluationPage")),
  },
  {
    moduleCode: "curriculum",
    path: "curriculum",
    labelKey: "nav.curriculum",
    permission: "curriculum.view_academicprogram",
    Component: lazy(() => import("@/features/curriculum/CurriculumPage")),
  },
  {
    moduleCode: "improvement_plans",
    path: "improvement-plans",
    labelKey: "nav.improvement",
    permission: "improvement_plans.view_improvementplan",
    Component: lazy(() => import("@/features/improvement-plans/ImprovementPage")),
  },
  {
    moduleCode: "module_registry",
    path: "administration",
    labelKey: "nav.administration",
    permission: "module_registry.view_modulestate",
    Component: lazy(() => import("@/features/administration/AdministrationPage")),
  },
];
