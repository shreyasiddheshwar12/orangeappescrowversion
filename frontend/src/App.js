import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Toaster } from 'sonner';
import { AuthProvider, useAuth } from './lib/auth';
import { LogoMark } from './components/orange/Logo';
import Genie from './components/orange/Genie';

// Pages
import Landing from './pages/Landing';
import Offer from './pages/Offer';
import Legal from './pages/Legal';
import Login from './pages/Login';
import Signup from './pages/Signup';
import CreatorOnboarding from './pages/onboarding/CreatorOnboarding';
import BusinessOnboarding from './pages/onboarding/BusinessOnboarding';
import CreatorDashboard from './pages/dashboard/CreatorDashboard';
import BusinessDashboard from './pages/dashboard/BusinessDashboard';
import CreatorProfile from './pages/profile/CreatorProfile';
import BusinessProfile from './pages/profile/BusinessProfile';
import Chat from './pages/Chat';
import InstagramCallback from './pages/InstagramCallback';
import MediaKitPage from './pages/MediaKitPage';

import './App.css';

// Protected Route Component
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center" aria-busy="true">
        <LogoMark size={40} className="animate-pulse" />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to={user.role === 'creator' ? '/dashboard/creator' : '/dashboard/business'} replace />;
  }

  return children;
};

// Public Route (redirects if already logged in)
const PublicRoute = ({ children }) => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center" aria-busy="true">
        <LogoMark size={40} className="animate-pulse" />
      </div>
    );
  }

  if (user) {
    if (!user.hasCompletedOnboarding) {
      return <Navigate to={user.role === 'creator' ? '/onboarding/creator' : '/onboarding/business'} replace />;
    }
    return <Navigate to={user.role === 'creator' ? '/dashboard/creator' : '/dashboard/business'} replace />;
  }

  return children;
};

function AppRoutes() {
  return (
    <Routes>
      {/* Public Routes */}
      <Route path="/" element={<Landing />} />
      <Route path="/o/:slug" element={<Offer />} />
      {["/terms", "/privacy", "/refunds", "/contact"].map((p) => <Route key={p} path={p} element={<Legal />} />)}
      <Route path="/login" element={<PublicRoute><Login /></PublicRoute>} />
      <Route path="/signup" element={<PublicRoute><Signup /></PublicRoute>} />
      <Route path="/instagram/callback" element={<ProtectedRoute><InstagramCallback /></ProtectedRoute>} />
      <Route path="/media-kit/:id" element={<ProtectedRoute><MediaKitPage /></ProtectedRoute>} />
      
      {/* Onboarding Routes */}
      <Route 
        path="/onboarding/creator" 
        element={
          <ProtectedRoute allowedRoles={['creator']}>
            <CreatorOnboarding />
          </ProtectedRoute>
        } 
      />
      <Route 
        path="/onboarding/business" 
        element={
          <ProtectedRoute allowedRoles={['business']}>
            <BusinessOnboarding />
          </ProtectedRoute>
        } 
      />
      
      {/* Dashboard Routes */}
      <Route 
        path="/dashboard/creator" 
        element={
          <ProtectedRoute allowedRoles={['creator']}>
            <CreatorDashboard />
          </ProtectedRoute>
        } 
      />
      <Route 
        path="/dashboard/business" 
        element={
          <ProtectedRoute allowedRoles={['business']}>
            <BusinessDashboard />
          </ProtectedRoute>
        } 
      />
      
      {/* Public Profile Routes - Now protected for marketplace access */}
      <Route 
        path="/profile/creator/:id" 
        element={
          <ProtectedRoute>
            <CreatorProfile />
          </ProtectedRoute>
        } 
      />
      <Route 
        path="/profile/business/:id" 
        element={
          <ProtectedRoute>
            <BusinessProfile />
          </ProtectedRoute>
        } 
      />
      <Route 
        path="/profile/brand/:id" 
        element={
          <ProtectedRoute>
            <BusinessProfile />
          </ProtectedRoute>
        } 
      />
      
      {/* Chat Route */}
      <Route 
        path="/chat/:requestId" 
        element={
          <ProtectedRoute>
            <Chat />
          </ProtectedRoute>
        } 
      />
      
      {/* Catch all - redirect to landing */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
        <Genie />
        <Toaster 
          position="top-center" 
          toastOptions={{
            style: {
              background: '#fff',
              border: '1px solid #E9E2D9',
              borderRadius: '10px',
              color: '#242323',
            },
          }}
        />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
