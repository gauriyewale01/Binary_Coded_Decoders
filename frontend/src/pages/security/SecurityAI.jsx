import { PageTitle } from '@/components/common/Feedback';
import { useAuth } from '@/context/AuthContext';
import { config } from '@/services/config';
import { SecurityAIPanel } from '@/components/security-ai/SecurityAIPanel';

export default function SecurityAI() {
  const { getToken } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="Security AI" description="Public-safety decision support from live incidents, security updates, evacuation notices and satellite estimates. Labeled by source; never treats satellite output as ground truth." />
      <SecurityAIPanel apiBaseUrl={config.apiBaseUrl} getAuthToken={getToken} />
    </div>
  );
}
