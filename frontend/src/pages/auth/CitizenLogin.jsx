import { useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Eye, EyeOff, ShieldCheck, HeartHandshake, MapPin, LockKeyhole } from 'lucide-react';
import { Field, Input } from '@/components/ui/field';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { useAuth } from '@/context/AuthContext';
import { homePathFor } from '@/services/authService';

const emailRe = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function CitizenLogin() {
  const { user, signIn } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [v, setV] = useState({ email: '', password: '' });
  const [errs, setErrs] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  if (user) return <Navigate to={homePathFor(user)} replace />;

  const submit = async (e) => {
    e.preventDefault();
    const x = {};
    if (!emailRe.test(v.email.trim())) x.email = 'Enter a valid email address.';
    if (!v.password) x.password = 'Enter your password.';
    setErrs(x); setError('');
    if (Object.keys(x).length) return;
    setBusy(true);
    try {
      const session = await signIn(v);
      const destination = homePathFor(session.user);
      nav(loc.state?.from || destination, { replace: true });
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="aegis-auth-page">
      <section className="aegis-auth-visual" aria-label="AEGIS emergency response">
        <div className="aegis-auth-image" />
        <div className="aegis-auth-shade" />
        <div className="aegis-auth-brand">
          <div className="aegis-brand-mark">A</div>
          <div><span>AEGIS</span><small>DISASTER RESPONSE NETWORK</small></div>
        </div>
        <div className="aegis-auth-story">
          <span className="aegis-eyebrow"><span /> READY. RESPONSIVE. RELIABLE.</span>
          <h1>When every second matters,<br /><em>help is closer.</em></h1>
          <p>One connected place to report emergencies, find verified assistance and stay informed when it matters most.</p>
          <div className="aegis-visual-points">
            <div><ShieldCheck /><span><b>Verified response</b><small>Coordinated support from trusted teams</small></span></div>
            <div><MapPin /><span><b>Local awareness</b><small>Public alerts and nearby assistance</small></span></div>
            <div><HeartHandshake /><span><b>People first</b><small>Support for individuals and families</small></span></div>
          </div>
        </div>
        <div className="aegis-image-caption">A connected response. A safer community.</div>
      </section>

      <section className="aegis-auth-form-side">
        <div className="aegis-auth-mobile-brand"><div className="aegis-brand-mark">A</div><div><b>AEGIS</b><small>DISASTER RESPONSE NETWORK</small></div></div>
        <main id="main" className="aegis-login-card">
          <div className="aegis-form-kicker">WELCOME BACK</div>
          <h2>Sign in to AEGIS</h2>
          <p className="aegis-form-intro">Access your account to get help, share updates and track your requests.</p>
          {loc.state?.notice && <Alert variant="info" className="mb-4">{loc.state.notice}</Alert>}
          {error && <Alert variant="error" className="mb-4" title="Sign in failed">{error}</Alert>}
          <form onSubmit={submit} noValidate className="aegis-login-form">
            <Field label="Email address" required error={errs.email}>{(p) => <Input {...p} type="email" autoComplete="email" placeholder="you@example.com" value={v.email} onChange={(e) => setV({ ...v, email: e.target.value })} />}</Field>
            <Field label="Password" required error={errs.password}>
              {(p) => <div className="aegis-password-wrap"><Input {...p} type={showPassword ? 'text' : 'password'} autoComplete="current-password" placeholder="Enter your password" value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} /><button type="button" className="aegis-password-toggle" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff /> : <Eye />}</button></div>}
            </Field>
            <div className="aegis-login-meta"><span><LockKeyhole /> Secure sign in</span><span>Protected access</span></div>
            <Button type="submit" className="w-full aegis-login-submit" loading={busy}>Sign in <ArrowRight className="ml-2 h-4 w-4" /></Button>
          </form>
          <div className="aegis-register-prompt">New to AEGIS? <Link to="/register">Create an account <ArrowRight /></Link></div>
          <div className="aegis-login-help">Need emergency help right now? <Link to="/report">Submit a public emergency report</Link></div>
        </main>
        <footer className="aegis-auth-footer">© 2026 AEGIS · Built for safer, more resilient communities</footer>
      </section>
    </div>
  );
}
