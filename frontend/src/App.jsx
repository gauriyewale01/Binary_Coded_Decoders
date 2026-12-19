import { AdminSatellite } from '@/pages/department/AdminSatellite';
import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { homePathFor } from '@/services/authService';
import { Spinner } from '@/components/common/Feedback';
import { StaffStandaloneLayout } from '@/layouts/StaffStandaloneLayout';
import { RequireDepartment, RequireRole } from '@/layouts/guards';
import { CitizenLayout } from '@/layouts/CitizenLayout';
import { DepartmentLayout } from '@/layouts/DepartmentLayout';
import { RescueLayout } from '@/pages/rescue/RescueLayout';
import { FoodResourcesLayout } from '@/pages/food-resources/FoodResourcesLayout';
import { MedicalLayout } from '@/pages/medical/MedicalLayout';
import { SecurityLayout } from '@/pages/security/SecurityLayout';
import { LanguageProvider } from '@/context/LanguageContext';
import CitizenLogin from '@/pages/auth/CitizenLogin';
import Register from '@/pages/auth/Register';
import Dashboard from '@/pages/citizen/Dashboard';
import EmergencySos from '@/pages/citizen/EmergencySos';
import Report from '@/pages/citizen/Report';
import History from '@/pages/citizen/History';
import CitizenIncidentDetail from '@/pages/citizen/IncidentDetail';
import Assistance from '@/pages/citizen/Assistance';
import Notifications from '@/pages/citizen/Notifications';
import Profile from '@/pages/citizen/Profile';
import PublicMap from '@/pages/citizen/Map';
import Chatbot from '@/pages/citizen/Chatbot';
import FamilyAssistance from '@/pages/citizen/FamilyAssistance';
import DepartmentOverview from '@/pages/department/Overview';
import DepartmentIncidents from '@/pages/department/Incidents';
import DepartmentIncidentDetail from '@/pages/department/IncidentDetail';
import AdminSos from '@/pages/department/SosManagement';
import AdminMap from '@/pages/department/LiveMap';
import {
  AdminDepartments, AdminOrganizations, AdminTeams,
  AdminAssignments, AdminCoordination, AdminEvacuation, AdminResources,
  AdminNotifications, AdminAnalytics, AdminAudit, AdminProfile, AdminSettings,
} from '@/pages/department/AdminModules';
import RescueDashboard from '@/pages/rescue/RescueDashboard';
import {
  RescueAssignedIncidents, RescueSosQueue, RescueOperationsMap,
  RescueTeams, RescueAvailability, RescueAssignments, RescueFieldUpdates,
  RescueRequirements, RescueCoordination, RescueOrganizations, RescuePersonnel,
  RescueCapabilities, RescueEquipment, RescueAnalytics, RescueNotifications,
  RescueProfile, RescueSettings,
} from '@/pages/rescue/RescuePages';
import FoodResourcesDashboard from '@/pages/food-resources/FoodResourcesDashboard';
import {
  FrRequests, FrInventory, FrAllocations, FrDistributions, FrDeliveries,
  FrOperationsMap, FrOrganizations, FrSuppliers, FrWarehouses,
  FrDistributionCentres, FrKitchens, FrTeams, FrPersonnel, FrShortages,
  FrCoordination, FrFieldUpdates, FrAnalytics, FrNotifications,
  FrProfile, FrSettings,
} from '@/pages/food-resources/FoodResourcesPages';
import MedicalDashboard from '@/pages/medical/MedicalDashboard';
import { MedicalAiDashboard, MedSituationReport, MedHospitals, MedAmbulances, MedHospitalAvailability, MedResources, MedTransfers, MedCoordination, MedFieldUpdates } from '@/pages/medical/MedicalAiPages';
import {
  MedAssignments, MedRequests, MedOperationsMap,
  MedOrganizations, MedTeams, MedPersonnel,
  MedBloodBanks, MedAnalytics,
  MedNotifications, MedProfile, MedSettings,
} from '@/pages/medical/MedicalPages';
import SecurityDashboard from '@/pages/security/SecurityDashboard';
import {
  SecAssignments, SecRequests, SecIncidents, SecOperationsMap, SecOrganizations,
  SecTeams, SecPersonnel, SecTeamAvailability, SecEvacuation, SecCrowd,
  SecRestrictedAreas, SecAccessCoordination, SecCoordination, SecFieldUpdates,
  SecAnalytics, SecNotifications, SecProfile, SecSettings,
} from '@/pages/security/SecurityPages';
import AdminAI from '@/pages/department/AdminAI';
import RescueAI from '@/pages/rescue/RescueAI';
import FoodResourcesAI from '@/pages/food-resources/FoodResourcesAI';
import SecurityAI from '@/pages/security/SecurityAI';
import VictimAssistant from '@/pages/citizen/VictimAssistant';
import NotFound from '@/pages/NotFound';
import PendingVerification from '@/pages/auth/PendingVerification';
import Approvals from '@/pages/department/Approvals';
import SharedOperations from '@/pages/department/SharedOperations';

function HomeRedirect() {
  const { user, loading } = useAuth();
  if (loading) return <div className="p-8"><Spinner label="Checking your session…" /></div>;
  return <Navigate to={user ? homePathFor(user) : '/login'} replace />;
}

export default function App() {
  return (
    <LanguageProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[60] focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:font-semibold">Skip to main content</a>
      <Routes>
        <Route path="/" element={<HomeRedirect />} />
        <Route path="/login" element={<CitizenLogin />} />
        <Route path="/register" element={<Register />} />
        <Route path="/pending" element={<PendingVerification />} />
        <Route path="/department/login" element={<CitizenLogin />} />

        {/* Public pages inside the citizen shell (reporting must work without an account) */}
        <Route element={<CitizenLayout />}>
          <Route path="/report" element={<Report />} />
          <Route path="/assistance" element={<Assistance />} />
          <Route path="/citizen/sos" element={<EmergencySos />} />
          <Route path="/citizen/map" element={<PublicMap />} />
          <Route path="/citizen/safety" element={<Chatbot />} />
          <Route path="/citizen/family" element={<FamilyAssistance />} />
          <Route path="/citizen/notifications" element={<Notifications />} />
          <Route element={<RequireRole role="citizen" />}>
            <Route path="/citizen" element={<Dashboard />} />
            <Route path="/citizen/assistant" element={<VictimAssistant />} />
            <Route path="/citizen/report" element={<Report />} />
            <Route path="/citizen/history" element={<History />} />
            <Route path="/citizen/history/:id" element={<CitizenIncidentDetail />} />
            <Route path="/citizen/profile" element={<Profile />} />
          </Route>
        </Route>

        <Route element={<RequireRole role="staff" />}>
          <Route element={<StaffStandaloneLayout />}>
            <Route path="/approvals" element={<Approvals />} />
          </Route>
          <Route element={<RequireDepartment department="Administration" />}>
          <Route element={<DepartmentLayout />}>
            <Route path="/department" element={<DepartmentOverview />} />
            <Route path="/department/incidents" element={<DepartmentIncidents />} />
            <Route path="/department/incidents/:id" element={<DepartmentIncidentDetail />} />
            <Route path="/department/sos" element={<AdminSos />} />
            <Route path="/department/map" element={<AdminMap />} />
            <Route path="/department/satellite" element={<AdminSatellite />} />
            <Route path="/department/departments" element={<AdminDepartments />} />
            <Route path="/department/organizations" element={<AdminOrganizations />} />
            <Route path="/department/teams" element={<AdminTeams />} />
            <Route path="/department/assignments" element={<AdminAssignments />} />
            <Route path="/department/coordination" element={<AdminCoordination />} />
            <Route path="/department/shared-operations" element={<SharedOperations />} />
            <Route path="/department/evacuation" element={<AdminEvacuation />} />
            <Route path="/department/resources" element={<AdminResources />} />
            <Route path="/department/notifications" element={<AdminNotifications />} />
            <Route path="/department/analytics" element={<AdminAnalytics />} />
            <Route path="/department/audit" element={<AdminAudit />} />
            <Route path="/department/ai" element={<AdminAI />} />
            <Route path="/department/profile" element={<AdminProfile />} />
            <Route path="/department/settings" element={<AdminSettings />} />
          </Route>
          </Route>

          <Route element={<RequireDepartment department="Rescue" />}>
          <Route element={<RescueLayout />}>
            <Route path="/rescue" element={<RescueDashboard />} />
            <Route path="/rescue/ai" element={<RescueAI />} />
            <Route path="/rescue/incidents" element={<RescueAssignedIncidents />} />
            <Route path="/rescue/map" element={<RescueOperationsMap />} />
            <Route path="/rescue/sos" element={<RescueSosQueue />} />
            <Route path="/rescue/teams" element={<RescueTeams />} />
            <Route path="/rescue/availability" element={<RescueAvailability />} />
            <Route path="/rescue/assignments" element={<RescueAssignments />} />
            <Route path="/rescue/field-updates" element={<RescueFieldUpdates />} />
            <Route path="/rescue/requirements" element={<RescueRequirements />} />
            <Route path="/rescue/coordination" element={<RescueCoordination />} />
            <Route path="/rescue/shared-operations" element={<SharedOperations />} />
            <Route path="/rescue/organizations" element={<RescueOrganizations />} />
            <Route path="/rescue/personnel" element={<RescuePersonnel />} />
            <Route path="/rescue/capabilities" element={<RescueCapabilities />} />
            <Route path="/rescue/equipment" element={<RescueEquipment />} />
            <Route path="/rescue/analytics" element={<RescueAnalytics />} />
            <Route path="/rescue/notifications" element={<RescueNotifications />} />
            <Route path="/rescue/profile" element={<RescueProfile />} />
            <Route path="/rescue/settings" element={<RescueSettings />} />
          </Route>
          </Route>

          <Route element={<RequireDepartment department="Food & Resources" />}>
          <Route element={<FoodResourcesLayout />}>
            <Route path="/food-resources" element={<FoodResourcesDashboard />} />
            <Route path="/food-resources/ai" element={<FoodResourcesAI />} />
            <Route path="/food-resources/requests" element={<FrRequests />} />
            <Route path="/food-resources/inventory" element={<FrInventory />} />
            <Route path="/food-resources/allocations" element={<FrAllocations />} />
            <Route path="/food-resources/distributions" element={<FrDistributions />} />
            <Route path="/food-resources/deliveries" element={<FrDeliveries />} />
            <Route path="/food-resources/map" element={<FrOperationsMap />} />
            <Route path="/food-resources/organizations" element={<FrOrganizations />} />
            <Route path="/food-resources/suppliers" element={<FrSuppliers />} />
            <Route path="/food-resources/warehouses" element={<FrWarehouses />} />
            <Route path="/food-resources/distribution-centres" element={<FrDistributionCentres />} />
            <Route path="/food-resources/kitchens" element={<FrKitchens />} />
            <Route path="/food-resources/teams" element={<FrTeams />} />
            <Route path="/food-resources/personnel" element={<FrPersonnel />} />
            <Route path="/food-resources/shortages" element={<FrShortages />} />
            <Route path="/food-resources/coordination" element={<FrCoordination />} />
            <Route path="/food-resources/shared-operations" element={<SharedOperations />} />
            <Route path="/food-resources/field-updates" element={<FrFieldUpdates />} />
            <Route path="/food-resources/analytics" element={<FrAnalytics />} />
            <Route path="/food-resources/notifications" element={<FrNotifications />} />
            <Route path="/food-resources/profile" element={<FrProfile />} />
            <Route path="/food-resources/settings" element={<FrSettings />} />
          </Route>
          </Route>

          <Route element={<RequireDepartment department="Medical" />}>
          <Route element={<MedicalLayout />}>
            <Route path="/medical" element={<MedicalDashboard />} />
            <Route path="/medical/ai" element={<MedicalAiDashboard />} />
            <Route path="/medical/situation-report" element={<MedSituationReport />} />
            <Route path="/medical/assignments" element={<MedAssignments />} />
            <Route path="/medical/requests" element={<MedRequests />} />
            <Route path="/medical/map" element={<MedOperationsMap />} />
            <Route path="/medical/hospitals" element={<MedHospitals />} />
            <Route path="/medical/ambulances" element={<MedAmbulances />} />
            <Route path="/medical/organizations" element={<MedOrganizations />} />
            <Route path="/medical/teams" element={<MedTeams />} />
            <Route path="/medical/personnel" element={<MedPersonnel />} />
            <Route path="/medical/hospital-availability" element={<MedHospitalAvailability />} />
            <Route path="/medical/resources" element={<MedResources />} />
            <Route path="/medical/transfers" element={<MedTransfers />} />
            <Route path="/medical/blood-banks" element={<MedBloodBanks />} />
            <Route path="/medical/coordination" element={<MedCoordination />} />
            <Route path="/medical/shared-operations" element={<SharedOperations />} />
            <Route path="/medical/field-updates" element={<MedFieldUpdates />} />
            <Route path="/medical/analytics" element={<MedAnalytics />} />
            <Route path="/medical/notifications" element={<MedNotifications />} />
            <Route path="/medical/profile" element={<MedProfile />} />
            <Route path="/medical/settings" element={<MedSettings />} />
          </Route>
          </Route>

          <Route element={<RequireDepartment department="Security" />}>
          <Route element={<SecurityLayout />}>
            <Route path="/security" element={<SecurityDashboard />} />
            <Route path="/security/ai" element={<SecurityAI />} />
            <Route path="/security/assignments" element={<SecAssignments />} />
            <Route path="/security/requests" element={<SecRequests />} />
            <Route path="/security/incidents" element={<SecIncidents />} />
            <Route path="/security/map" element={<SecOperationsMap />} />
            <Route path="/security/organizations" element={<SecOrganizations />} />
            <Route path="/security/teams" element={<SecTeams />} />
            <Route path="/security/personnel" element={<SecPersonnel />} />
            <Route path="/security/team-availability" element={<SecTeamAvailability />} />
            <Route path="/security/evacuation" element={<SecEvacuation />} />
            <Route path="/security/crowd" element={<SecCrowd />} />
            <Route path="/security/restricted-areas" element={<SecRestrictedAreas />} />
            <Route path="/security/access-coordination" element={<SecAccessCoordination />} />
            <Route path="/security/coordination" element={<SecCoordination />} />
            <Route path="/security/shared-operations" element={<SharedOperations />} />
            <Route path="/security/field-updates" element={<SecFieldUpdates />} />
            <Route path="/security/analytics" element={<SecAnalytics />} />
            <Route path="/security/notifications" element={<SecNotifications />} />
            <Route path="/security/profile" element={<SecProfile />} />
            <Route path="/security/settings" element={<SecSettings />} />
          </Route>
          </Route>
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </LanguageProvider>
  );
}
