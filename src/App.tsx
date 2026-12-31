import { lazy, Suspense } from "react";
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Outlet, Navigate } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import Navbar from "@/components/ui/navbar";
import ScrollToTop from "@/components/ScrollToTop";
import BackToTop from "@/components/BackToTop";
import Home from "./pages/Home";
import PlayerDashboard from "./pages/PlayerDashboard";
import Training from "./pages/Training";
import Ranking from "./pages/Ranking";
import Duels from "./pages/Duels";
import About from "./pages/About";
import Clubs from "./pages/Clubs";

const PlayerProfile = lazy(() => import("./pages/PlayerProfile"));
const CoachDashboard = lazy(() => import("./pages/CoachDashboard"));
const MatchAnalysis = lazy(() => import("./pages/MatchAnalysis"));
const MatchAnalysisDetail = lazy(() => import("./pages/MatchAnalysisDetail"));
const AdminReferrals = lazy(() => import("./pages/admin/AdminReferrals"));
const AdminResearch = lazy(() => import("./pages/admin/AdminResearch"));
const ResearchGold = lazy(() => import("./pages/admin/ResearchGold"));
const ResearchReview = lazy(() => import("./pages/admin/ResearchReview"));
const AdminClubRequests = lazy(() => import("./pages/admin/AdminClubRequests"));

import NotFound from "./pages/NotFound";
import JoinTeam from "./pages/JoinTeam";
import PrivacyPolicy from "./pages/PrivacyPolicy";
import TermsOfService from "./pages/TermsOfService";
import DemoJoinTeam from "./pages/DemoJoinTeam";
import Register from "./pages/Register";
import VerifyEmail from "./pages/VerifyEmail";
import Login from "./pages/Login";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import DeleteAccount from "./pages/DeleteAccount";
import { NativeChrome } from "@/native/NativeChrome";
import Footer from "@/components/ui/Footer";
import { DemoProvider } from "@/demo/DemoContext";
import { OnboardingTour } from "@/components/onboarding/OnboardingTour";
import { startUserIdTracking } from "@/lib/analytics";
import { startReferralCapture } from "@/lib/referral";

const queryClient = new QueryClient();
startUserIdTracking();
startReferralCapture();

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, isLoaded } = useCurrentUser();
  if (!isLoaded) return <div className="flex items-center justify-center min-h-screen"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

const App = () => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <Toaster />
      <Sonner />
      <BrowserRouter>
        <ScrollToTop />
        <NativeChrome />
        <div className="min-h-screen bg-background">
          <Navbar />
          <Routes>
            <Route path="/" element={<Home />} />

            {/* Auth Routes */}
            <Route path="/register" element={<Register />} />
            <Route path="/verify-email" element={<VerifyEmail />} />
            <Route path="/login" element={<Login />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<ResetPassword />} />

            {/* Protected Routes */}
            <Route path="/player-dashboard" element={<ProtectedRoute><PlayerDashboard /></ProtectedRoute>} />
            <Route path="/coach-dashboard" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><CoachDashboard /></Suspense></ProtectedRoute>} />
            <Route path="/player/:id" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><PlayerProfile /></Suspense></ProtectedRoute>} />
            <Route path="/training" element={<ProtectedRoute><Training /></ProtectedRoute>} />
            <Route path="/ranking" element={<ProtectedRoute><Ranking /></ProtectedRoute>} />
            <Route path="/duels" element={<ProtectedRoute><Duels /></ProtectedRoute>} />
            <Route path="/join-team" element={<ProtectedRoute><JoinTeam /></ProtectedRoute>} />
            <Route path="/match-analysis" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><MatchAnalysis /></Suspense></ProtectedRoute>} />
            <Route path="/match-analysis/:id" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><MatchAnalysisDetail /></Suspense></ProtectedRoute>} />

            {/* Internal: creator referral program. The page itself checks is_admin(). */}
            <Route path="/admin/referrals" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><AdminReferrals /></Suspense></ProtectedRoute>} />
            <Route path="/admin/club-requests" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><AdminClubRequests /></Suspense></ProtectedRoute>} />
            <Route path="/admin/research" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><AdminResearch /></Suspense></ProtectedRoute>} />
            <Route path="/admin/research/gold/:segmentId" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><ResearchGold /></Suspense></ProtectedRoute>} />
            <Route path="/admin/research/review/:segmentId" element={<ProtectedRoute><Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><ResearchReview /></Suspense></ProtectedRoute>} />

            <Route path="/about" element={<About />} />
            <Route path="/clubs" element={<Clubs />} />
            <Route path="/privacy" element={<PrivacyPolicy />} />
            <Route path="/terms" element={<TermsOfService />} />
            <Route path="/delete-account" element={<DeleteAccount />} />

            {/* Demo Routes (no Clerk auth required) */}
            <Route path="/demo" element={<DemoProvider><Outlet /></DemoProvider>}>
              <Route index element={<PlayerDashboard />} />
              <Route path="home" element={<Home />} />
              <Route path="coach-dashboard" element={<Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><CoachDashboard /></Suspense>} />
              <Route path="player/:id" element={<Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><PlayerProfile /></Suspense>} />
              <Route path="training" element={<Training />} />
              <Route path="ranking" element={<Ranking />} />
              <Route path="duels" element={<Duels />} />
              <Route path="join-team" element={<DemoJoinTeam />} />
              <Route path="match-analysis" element={<Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><MatchAnalysis /></Suspense>} />
              <Route path="match-analysis/:id" element={<Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-primary" /></div>}><MatchAnalysisDetail /></Suspense>} />
            </Route>

            {/* ADD ALL CUSTOM ROUTES ABOVE THE CATCH-ALL "*" ROUTE */}
            <Route path="*" element={<NotFound />} />
          </Routes>
          <Footer />
        </div>
        <OnboardingTour />
        <BackToTop />
      </BrowserRouter>
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;
