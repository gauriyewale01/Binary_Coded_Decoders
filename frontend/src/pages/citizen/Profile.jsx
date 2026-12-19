import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LogOut, Bell, Languages, Accessibility } from 'lucide-react';
import { Field, Input } from '@/components/ui/field';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle } from '@/components/common/Feedback';
import { useAuth } from '@/context/AuthContext';

export default function Profile() {
  const { user, updateProfile, signOut } = useAuth();
  const nav = useNavigate();
  const [name, setName] = useState(user.name);
  const [phone, setPhone] = useState(user.phone || '');
  const [errs, setErrs] = useState({});
  const [msg, setMsg] = useState({ type: '', text: '' });
  const [busy, setBusy] = useState(false);
  const [language, setLanguage] = useState(localStorage.getItem('aegis.language') || 'English');
  const [notifications, setNotifications] = useState(localStorage.getItem('aegis.notifications') !== 'off');
  const [largeText, setLargeText] = useState(localStorage.getItem('aegis.largeText') === 'on');

  const save = async (e) => {
    e.preventDefault();
    const x = {};
    if (name.trim().length < 2) x.name = 'Enter your full name.';
    if (phone && !/^[+\d][\d\s-]{6,17}$/.test(phone.trim())) x.phone = 'Enter a valid phone number, for example +91 98765 43210.';
    setErrs(x); setMsg({ type: '', text: '' });
    if (Object.keys(x).length) return;
    setBusy(true);
    try { await updateProfile({ name: name.trim(), phone: phone.trim() }); setMsg({ type: 'success', text: 'Profile saved.' }); }
    catch (err) { setMsg({ type: 'error', text: err.message }); } finally { setBusy(false); }
  };

  return (
    <>
      <PageTitle title="Profile and account" />
      <div className="grid max-w-3xl gap-6">
        <form onSubmit={save} noValidate className="panel space-y-4 p-5">
          {msg.text && <Alert variant={msg.type}>{msg.text}</Alert>}
          <Field label="Full name" required error={errs.name}>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />}</Field>
          <Field label="Email" hint="Email cannot be changed here.">{(p) => <Input {...p} value={user.email} readOnly disabled />}</Field>
          <Field label="Phone" error={errs.phone} hint="Used only so responders can reach you.">{(p) => <Input {...p} type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} autoComplete="tel" />}</Field>
          <Button type="submit" loading={busy}>Save profile</Button>
        </form>
        <div className="panel space-y-4 p-5">
          <h2 className="panel-title">Preferences</h2>
          <label className="flex items-center justify-between gap-3 text-sm"><span className="flex items-center gap-2 font-medium"><Languages className="h-4 w-4"/>Preferred language</span><select value={language} onChange={e=>{setLanguage(e.target.value);localStorage.setItem('aegis.language',e.target.value);}} className="rounded-md border border-slate-300 bg-white px-3 py-2"><option>English</option><option>हिन्दी</option><option>मराठी</option></select></label>
          <label className="flex items-center justify-between gap-3 text-sm"><span className="flex items-center gap-2 font-medium"><Bell className="h-4 w-4"/>Notifications</span><input type="checkbox" checked={notifications} onChange={e=>{setNotifications(e.target.checked);localStorage.setItem('aegis.notifications',e.target.checked?'on':'off');}}/></label>
          <label className="flex items-center justify-between gap-3 text-sm"><span className="flex items-center gap-2 font-medium"><Accessibility className="h-4 w-4"/>Larger text preference</span><input type="checkbox" checked={largeText} onChange={e=>{setLargeText(e.target.checked);localStorage.setItem('aegis.largeText',e.target.checked?'on':'off');document.documentElement.classList.toggle('aegis-large-text',e.target.checked);}}/></label>
        </div>
        <div className="panel p-5">
          <h2 className="panel-title">Account</h2>
          <p className="mt-1 text-sm text-slate-700">Role: Citizen</p>
          <Button variant="outline" className="mt-4" onClick={async () => { await signOut(); nav('/'); }}><LogOut className="h-4 w-4" aria-hidden="true" />Sign out</Button>
        </div>
      </div>
    </>
  );
}
