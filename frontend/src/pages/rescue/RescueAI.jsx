import { PageTitle } from '@/components/common/Feedback';
import { RescueAIPanel } from '@/components/rescue-ai/RescueAIPanel';

export default function RescueAI() {
  return (
    <div className="space-y-4">
      <PageTitle title="Rescue AI" description="Priority queue, cluster and team-matching suggestions from live incidents and rescue records. Suggestions never reserve or dispatch teams." />
      <RescueAIPanel />
    </div>
  );
}
