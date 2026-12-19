import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Logo } from '@/components/common/Logo';

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 px-4 text-center">
      <Logo />
      <h1 className="text-2xl font-bold">Page not found</h1>
      <p className="text-slate-700">The page you are looking for does not exist.</p>
      <div className="flex gap-3"><Link to="/"><Button>Go to home</Button></Link><Link to="/report"><Button variant="emergency">Report an emergency</Button></Link></div>
    </div>
  );
}
