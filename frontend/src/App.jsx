import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppLogo } from './components/AppLogo';
import { AdminPage } from './routes/AdminPage';
import { AdminRoute } from './routes/AdminRoute';
import { AdminSchemaPage } from './routes/AdminSchemaPage';
import { AdminUsersPage } from './routes/AdminUsersPage';
import { AuthCallbackPage } from './routes/AuthCallbackPage';
import { DatabasesPage } from './routes/DatabasesPage';
import { HelpPage } from './routes/HelpPage';
import { HomePage } from './routes/HomePage';
import { LoginPage } from './routes/LoginPage';
import { ProtectedRoute } from './routes/ProtectedRoute';
import { RegisterPage } from './routes/RegisterPage';
import { SettingsPage } from './routes/SettingsPage';
import { WorkspacePage } from './routes/WorkspacePage';
import { useAuthStore } from './store/useAuthStore';

export default function App() {
  const refresh = useAuthStore((s) => s.refresh);

  React.useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <BrowserRouter>
      <AppLogo />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/auth/callback" element={<AuthCallbackPage />} />
        <Route
          path="/databases"
          element={(
            <ProtectedRoute>
              <DatabasesPage />
            </ProtectedRoute>
          )}
        />
        <Route
          path="/workspace/*"
          element={(
            <ProtectedRoute>
              <WorkspacePage />
            </ProtectedRoute>
          )}
        />
        <Route
          path="/settings"
          element={(
            <ProtectedRoute>
              <SettingsPage />
            </ProtectedRoute>
          )}
        />
        <Route
          path="/help/:topicId?"
          element={(
            <ProtectedRoute>
              <HelpPage />
            </ProtectedRoute>
          )}
        />
        <Route
          path="/admin"
          element={(
            <AdminRoute>
              <AdminPage />
            </AdminRoute>
          )}
        />
        <Route
          path="/admin/schema"
          element={(
            <AdminRoute>
              <AdminSchemaPage />
            </AdminRoute>
          )}
        />
        <Route
          path="/admin/users"
          element={(
            <AdminRoute>
              <AdminUsersPage />
            </AdminRoute>
          )}
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
