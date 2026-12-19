import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ShieldCheck, UserRound, Building2, ChevronRight } from 'lucide-react';
import { AuthShell } from './AuthShell';
import { Field, Input } from '@/components/ui/field';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { useAuth } from '@/context/AuthContext';
import { DEPARTMENTS, getApprover } from '@/services/authService';

export default function Register() {
  const { user, signUp } = useAuth(); const nav = useNavigate();
  const [v, setV] = useState({ accountType: 'citizen', name: '', email: '', phone: '', password: '', confirm: '', department: 'Rescue', departmentRole: DEPARTMENTS.Rescue[0], organization: '', location: '', supportingDocument: '' });
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const roles = useMemo(() => DEPARTMENTS[v.department] || [], [v.department]);
  if (user) return <div className="p-8">You are already signed in. <Link to="/citizen" className="underline">Continue</Link></div>;
  const change = (key, value) => setV(old => ({ ...old, [key]: value, ...(key === 'department' ? { departmentRole: DEPARTMENTS[value][0] } : {}) }));
  const submit = async e => { e.preventDefault(); setError(''); if (!v.name.trim() || !v.email.includes('@') || v.password.length < 8 || v.password !== v.confirm || !v.phone.trim()) { setError('Enter valid details. Password must be at least 8 characters and both passwords must match.'); return; } if (v.accountType === 'department' && (!v.organization.trim() || !v.location.trim())) { setError('Enter your organization name and operating location.'); return; }
    setBusy(true); try { const result = await signUp(v); if (result?.pending) nav('/pending', { state: { approver: result.approver, email: v.email }, replace: true }); else nav('/citizen', { replace: true }); } catch (err) { setError(err.message); } finally { setBusy(false); } };
  return <AuthShell title="Create your AEGIS account" subtitle="Choose your account type. Department access is activated only after hierarchical verification." footer={<>Already registered? <Link className="font-semibold text-navy-700 underline" to="/login">Sign in</Link></>}>
    {error && <Alert variant="error" className="mb-4">{error}</Alert>}
    <form onSubmit={submit} className="space-y-4">
      <div className="grid grid-cols-2 gap-2">
        <button type="button" onClick={() => change('accountType','citizen')} className={`rounded-lg border p-3 text-left ${v.accountType==='citizen'?'border-navy-700 bg-navy-50':'border-slate-200'}`}><UserRound className="mb-2 h-5 w-5"/><b className="block text-sm">Citizen</b><span className="text-xs text-slate-600">Public user</span></button>
        <button type="button" onClick={() => change('accountType','department')} className={`rounded-lg border p-3 text-left ${v.accountType==='department'?'border-navy-700 bg-navy-50':'border-slate-200'}`}><Building2 className="mb-2 h-5 w-5"/><b className="block text-sm">Department</b><span className="text-xs text-slate-600">Official / team staff</span></button>
      </div>
      <Field label="Full name" required>{p=><Input {...p} value={v.name} onChange={e=>change('name',e.target.value)} autoComplete="name" />}</Field>
      <div className="grid gap-3 sm:grid-cols-2"><Field label="Email address" required>{p=><Input {...p} type="email" value={v.email} onChange={e=>change('email',e.target.value)} />}</Field><Field label="Mobile number" required>{p=><Input {...p} type="tel" value={v.phone} onChange={e=>change('phone',e.target.value)} />}</Field></div>
      {v.accountType === 'department' && <div className="space-y-3 rounded-lg border border-blue-100 bg-blue-50/60 p-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-navy-900"><ShieldCheck className="h-4 w-4"/>Department details</div>
        <Field label="Select department">{p=><select {...p} className="w-full rounded-md border border-slate-300 bg-white px-3 py-2" value={v.department} onChange={e=>change('department',e.target.value)}>{Object.keys(DEPARTMENTS).filter(x=>x!=='Administration').map(x=><option key={x}>{x}</option>)}</select>}</Field>
        <Field label="Select your requested role">{p=><select {...p} className="w-full rounded-md border border-slate-300 bg-white px-3 py-2" value={v.departmentRole} onChange={e=>change('departmentRole',e.target.value)}>{roles.map(x=><option key={x}>{x}</option>)}</select>}</Field>
        <Field label="Department / organization name" required>{p=><Input {...p} value={v.organization} onChange={e=>change('organization',e.target.value)} placeholder="e.g. Pune District Rescue Unit" />}</Field>
        <Field label="Operating location (State / District / City)" required>{p=><Input {...p} value={v.location} onChange={e=>change('location',e.target.value)} placeholder="e.g. Maharashtra / Pune / Pune" />}</Field>
        <Field label="Authorization / identity document" hint="PDF, JPG or PNG. Secure document transfer must be enabled by the backend before this file can be submitted.">{p=><input {...p} type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={e=>change('supportingDocument',e.target.files?.[0]?.name || '')} className="block w-full rounded-md border border-slate-300 bg-white p-2 text-sm" />}</Field>
        <div className="rounded-md border border-blue-200 bg-white p-3 text-sm"><p className="font-semibold">Verification route</p><p className="mt-1 text-slate-600">Your application will be sent to: <b className="text-navy-900">{getApprover(v.departmentRole)}</b>.</p><p className="mt-1 text-xs text-slate-500">You cannot access a department dashboard until this authority approves your account.</p></div>
      </div>}
      <div className="grid gap-3 sm:grid-cols-2"><Field label="Password" required>{p=><Input {...p} type="password" value={v.password} onChange={e=>change('password',e.target.value)} autoComplete="new-password" />}</Field><Field label="Confirm password" required>{p=><Input {...p} type="password" value={v.confirm} onChange={e=>change('confirm',e.target.value)} autoComplete="new-password" />}</Field></div>
      <Button type="submit" className="w-full" loading={busy}>Submit registration <ChevronRight className="h-4 w-4"/></Button>
    </form>
  </AuthShell>;
}
