import { PageTitle } from '@/components/common/Feedback';
import { useAuth } from '@/context/AuthContext';
import { FoodResourcesAIPanel } from '@/components/food-resources-ai/FoodResourcesAIPanel';

export default function FoodResourcesAI() {
  const { getToken } = useAuth();
  return (
    <div className="space-y-4">
      <PageTitle title="Food & Resources AI" description="Demand, shortage and delivery decision support built from live AEGIS records. Suggestions require officer approval; nothing is allocated or dispatched automatically." />
      <FoodResourcesAIPanel getToken={getToken} />
    </div>
  );
}
