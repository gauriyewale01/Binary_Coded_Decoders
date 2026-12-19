import { PageTitle } from '@/components/common/Feedback';
import { useAuth } from '@/context/AuthContext';
import { AdminAIPanel } from '@/components/admin-ai/AdminAIPanel';

export default function AdminAI() {
  const { getToken } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="Administration AI" description="Decision support for control-room officers. Consolidates live incidents, SOS, department updates and satellite estimates; every action stays with an authorised officer." />
      <AdminAIPanel getToken={getToken} />
    </div>
  );
}
