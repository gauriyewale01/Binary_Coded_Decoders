import { Link } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';

export function Footer() {
  return (
    <footer className="bg-navy-950 text-navy-200">
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 sm:grid-cols-3">
        <div>
          <Logo dark subtitle={false} />
          <p className="mt-3 max-w-xs text-sm">AI-Enabled Geospatial Intelligence System for disaster reporting and emergency coordination.</p>
        </div>
        <nav aria-label="Footer" className="text-sm">
          <p className="mb-2 font-semibold text-white">Platform</p>
          <ul className="space-y-1.5">
            <li><Link className="hover:underline" to="/report">Report an emergency</Link></li>
            <li><Link className="hover:underline" to="/assistance">Emergency assistance</Link></li>
            <li><Link className="hover:underline" to="/login">Citizen sign in</Link></li>
            <li><Link className="hover:underline" to="/department/login">Department sign in</Link></li>
          </ul>
        </nav>
        <div className="text-sm">
          <p className="mb-2 font-semibold text-white">Important</p>
          <p>AEGIS is a hackathon prototype built for Winter Hacks (AWS). It does not replace emergency services. In immediate danger, call <a className="font-semibold text-white underline" href="tel:112">112</a>.</p>
        </div>
      </div>
      <div className="border-t border-white/10 py-4 text-center text-xs">© {new Date().getFullYear()} AEGIS project team</div>
    </footer>
  );
}
