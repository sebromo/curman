import { Suspense, lazy } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, Route, Routes } from "react-router-dom";

import { AuthProvider } from "@/features/identity/AuthContext";

import { AccessProvider } from "./AccessContext";
import AppLayout from "./AppLayout";
import AuthLayout from "./AuthLayout";
import FeatureGuard from "./FeatureGuard";
import { FEATURES } from "./features";

// Each feature is a separate chunk, loaded when its route is first visited.
const HomePage = lazy(() => import("@/features/home/HomePage"));
const LoginPage = lazy(() => import("@/features/identity/LoginPage"));
const ForgotPasswordPage = lazy(() => import("@/features/identity/ForgotPasswordPage"));
const ResetPasswordPage = lazy(() => import("@/features/identity/ResetPasswordPage"));
const VerifyEmailPage = lazy(() => import("@/features/identity/VerifyEmailPage"));
const AccountPage = lazy(() => import("@/features/identity/AccountPage"));
const PublicSurveyPage = lazy(() => import("@/features/surveys/PublicSurveyPage"));

export default function App() {
  const { t } = useTranslation();
  return (
    <AuthProvider>
      <AccessProvider>
        <Suspense fallback={<p role="status">{t("status.loading")}</p>}>
          <Routes>
            <Route element={<AuthLayout />}>
              <Route path="login" element={<LoginPage />} />
              <Route path="forgot-password" element={<ForgotPasswordPage />} />
              <Route path="reset-password" element={<ResetPasswordPage />} />
              <Route path="accept-invitation" element={<ResetPasswordPage invitation />} />
              <Route path="verify-email" element={<VerifyEmailPage />} />
            </Route>
            <Route element={<AppLayout />}>
              <Route index element={<HomePage />} />
              <Route path="account" element={<AccountPage />} />
              <Route path="survey/:token" element={<PublicSurveyPage />} />
              {FEATURES.map((feature) => (
                <Route
                  key={feature.path}
                  path={`${feature.path}/*`}
                  element={
                    <FeatureGuard feature={feature}>
                      <feature.Component />
                    </FeatureGuard>
                  }
                />
              ))}
              <Route path="organization/*" element={<Navigate to="/institution" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </AccessProvider>
    </AuthProvider>
  );
}
