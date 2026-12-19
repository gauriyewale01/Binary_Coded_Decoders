import { useState } from 'react';
import {
  ClipboardList, Boxes, Share2, Truck, MapPinCheck, Map as MapIcon,
  Landmark, Factory, Warehouse, Store, Utensils, Users, UserCheck2,
  AlertTriangle, GitCompareArrows, Radio, BarChart3, Bell, UserCircle,
  Settings, ShieldAlert
} from 'lucide-react';
import { PageTitle } from '@/components/common/Feedback';
import { IncidentMap } from '@/components/map/IncidentMap';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';

import OperationalRecords from '@/components/dashboard/OperationalRecords';

export const FrRequests = () => <OperationalRecords department="food-resources" resource="requests" title="Resource Requests" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrInventory = () => <OperationalRecords department="food-resources" resource="inventory" title="Inventory Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrAllocations = () => <OperationalRecords department="food-resources" resource="allocations" title="Resource Allocation" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrDistributions = () => <OperationalRecords department="food-resources" resource="distributions" title="Distribution Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrDeliveries = () => <OperationalRecords department="food-resources" resource="deliveries" title="Delivery Tracking" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrOrganizations = () => <OperationalRecords department="food-resources" resource="organizations" title="Organization Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrSuppliers = () => <OperationalRecords department="food-resources" resource="suppliers" title="Supplier Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrWarehouses = () => <OperationalRecords department="food-resources" resource="warehouses" title="Warehouse Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrDistributionCentres = () => <OperationalRecords department="food-resources" resource="distribution-centres" title="Distribution Centre Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrKitchens = () => <OperationalRecords department="food-resources" resource="kitchens" title="Community Kitchen Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrTeams = () => <OperationalRecords department="food-resources" resource="teams" title="Team Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrPersonnel = () => <OperationalRecords department="food-resources" resource="personnel" title="Personnel Management" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrShortages = () => <OperationalRecords department="food-resources" resource="shortages" title="Shortage Monitoring" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrCoordination = () => <OperationalRecords department="food-resources" resource="coordination-requests" title="Cross-Department Requests" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrFieldUpdates = () => <OperationalRecords department="food-resources" resource="field-updates" title="Field Updates" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrNotifications = () => <OperationalRecords department="food-resources" resource="notifications" title="Notifications" detail="Resource records are persisted in Neon PostgreSQL. Quantities and delivery confirmations must reflect verified physical stock and field reports." />;
export const FrAnalytics = () => <OperationalRecords department="food-resources" resource="field-updates" title="Resource Reports & Analytics" />;

export function FrOperationsMap() {
  const { incidents } = useIncidents();
  const [selected, setSelected] = useState(null);
  return (
    <div className="space-y-4">
      <PageTitle title="Resource Operations Map" />
      <div className="panel p-4">
        <p className="mb-3 text-xs text-[#64748B]">
          Displays verified backend incident locations. Warehouse, distribution centre, community kitchen, and supplier layers render when backend geospatial endpoints are connected.
        </p>
        <IncidentMap incidents={incidents || []} selectedId={selected?.incident_id} onSelect={setSelected} className="h-[68vh] min-h-[420px]" ariaLabel="Resource operations map" />
      </div>
    </div>
  );
}

export function FrProfile() {
  const { user } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="My Profile" />
      <div className="panel max-w-2xl space-y-3 p-6 text-sm">
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-[#10243A] p-3 text-white"><UserCircle className="h-6 w-6" aria-hidden="true" /></span>
          <div>
            <h2 className="text-base font-bold text-[#10243A]">{user?.name || 'Resources Officer'}</h2>
            <p className="text-xs text-[#64748B]">{user?.departmentRole || 'Food & Resources Department Head'}</p>
          </div>
        </div>
        <dl className="grid gap-3 border-t border-[#E2E8F0] pt-4 sm:grid-cols-2">
          <div><dt className="text-[#64748B]">Email</dt><dd className="font-medium">{user?.email || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Role</dt><dd className="font-medium">{user?.departmentRole || 'Resources Officer'}</dd></div>
          <div><dt className="text-[#64748B]">Organization</dt><dd className="font-medium">{user?.organization || '—'}</dd></div>
          <div><dt className="text-[#64748B]">Region</dt><dd className="font-medium">{user?.jurisdiction || 'Assigned Region'}</dd></div>
        </dl>
      </div>
    </div>
  );
}

export function FrSettings() {
  return (
    <div className="space-y-4">
      <PageTitle title="Settings" />
      <div className="panel max-w-2xl space-y-2 p-6 text-sm">
        <div className="flex items-center gap-2 font-bold text-[#10243A]">
          <Settings className="h-4 w-4 text-[#16A34A]" aria-hidden="true" />
          Food &amp; Resources Settings
        </div>
        <p className="text-[#64748B]">Role permissions, warehouse access, and audit logging are enforced server-side.</p>
      </div>
    </div>
  );
}
