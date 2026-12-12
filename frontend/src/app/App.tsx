import { Suspense, lazy } from "react";
import { useTranslation } from "react-i18next";
import { Route, Routes } from "react-router-dom";

import { AuthProvider } from "@/features/identity/AuthContext";

import AppLayout from "./AppLayout";

// Each feature is a separate chunk, loaded when its route is first visited.
const HomePage = lazy(() => import("@/features/home/HomePage"));
const LoginPage = lazy(() => import("@/features/identity/LoginPage"));

export default function App() {
  const { t } = useTranslation();
  return (
    <AuthProvider>
      <Suspense fallback={<p role="status">{t("status.loading")}</p>}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<HomePage />} />
            <Route path="login" element={<LoginPage />} />
          </Route>
        </Routes>
      </Suspense>
    </AuthProvider>
  );
}
