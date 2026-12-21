import React from "react";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { loadTokensFromStorage } from "./shared/api/client";
import { LoginScreen } from "./auth/LoginScreen";
import { Dashboard } from "./Dashboard";

function Shell(): React.ReactElement {
  const { isAuthenticated } = useAuth();
  React.useEffect(() => {
    loadTokensFromStorage();
  }, []);
  if (!isAuthenticated) return <LoginScreen />;
  return <Dashboard />;
}

export function App(): React.ReactElement {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}