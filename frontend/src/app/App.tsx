import { Suspense, lazy } from "react";
import { useTranslation } from "react-i18next";
import { Route, Routes } from "react-router-dom";

import { AuthProvider } from "@/features/identity/AuthContext";

import { AccessProvider } from "./AccessContext";
import AppLayout from "./AppLayout";
import FeatureGuard from "./FeatureGuard";
import { FEATURES } from "./features";

// Each feature is a separate chunk, loaded when its route is first visited.
const HomePage = lazy(() => import("@/features/home/HomePage"));
const LoginPage = lazy(() => import("@/features/identity/LoginPage"));

export default function App() {
  const { t } = useTranslation();
  return (
    <AuthProvider>
      <AccessProvider>
        <Suspense fallback={<p role="status">{t("status.loading")}</p>}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route index element={<HomePage />} />
              <Route path="login" element={<LoginPage />} />
              {FEATURES.map((feature) => (
                <Route
                  key={feature.path}
                  path={feature.path}
                  element={
                    <FeatureGuard feature={feature}>
                      <feature.Component />
                    </FeatureGuard>
                  }
                />
              ))}
            </Route>
          </Routes>
        </Suspense>
      </AccessProvider>
    </AuthProvider>
  );
}
