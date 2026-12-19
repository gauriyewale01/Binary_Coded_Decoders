import { useCallback, useEffect, useRef, useState } from 'react';
import { Bot, X, Send, ShieldCheck, LoaderCircle, Sparkles, Mic, Volume2, VolumeX } from 'lucide-react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { request } from '@/services/api';
import { useLanguage } from '@/context/LanguageContext';
import AssistantAnswer from '@/components/common/AssistantAnswer';

const FALLBACK_GREETING = {
  title: 'AEGIS Citizen Assistant',
  message: 'Hello. I am the AEGIS assistant. Tell me what is happening and I will give clear, ordered safety steps. If someone is in immediate danger, call 112 and use SOS.',
  suggested_prompts: [
    'What should I do in a flood right now?',
    'How do I send an SOS?',
    'What happens after I submit a report?',
  ],
  role_label: 'Citizen',
};

const SPEECH_LOCALES = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN', bn: 'bn-IN', gu: 'gu-IN', pa: 'pa-IN', ta: 'ta-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', or: 'or-IN', as: 'as-IN', ur: 'ur-IN' };

export default function GlobalAegisAssistant() {
  const { user } = useAuth();
  const { lang } = useLanguage();
  const [voiceLanguage, setVoiceLanguage] = useState(lang || 'en');
  const [listening, setListening] = useState(false);
  const [speakReplies, setSpeakReplies] = useState(true);
  const [availableVoices, setAvailableVoices] = useState([]);
  const recognitionRef = useRef(null);
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [messages, setMessages] = useState([]);
  const [roleLabel, setRoleLabel] = useState(FALLBACK_GREETING.role_label);
  const [notice, setNotice] = useState(null);
  const [teamSosOpen, setTeamSosOpen] = useState(false);
  const [sosType, setSosType] = useState('medical');
  const [sosDescription, setSosDescription] = useState('');
  const [sosLocation, setSosLocation] = useState({ latitude: '', longitude: '' });
  const [sosResult, setSosResult] = useState(null);
  const seenRef = useRef(new Set());
  const endRef = useRef(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, open]);

  // Role-specific greeting and proactive suggested prompts (fallback for guests).
  useEffect(() => {
    let alive = true;
    if (!user) {
      setRoleLabel(FALLBACK_GREETING.role_label);
      setMessages([{
        role: 'assistant',
        content: FALLBACK_GREETING.message,
        structured: { title: FALLBACK_GREETING.title, summary: FALLBACK_GREETING.message, steps: [], sections: [], do_not: [], next_questions: FALLBACK_GREETING.suggested_prompts },
        suggested_prompts: FALLBACK_GREETING.suggested_prompts,
      }]);
      return () => { alive = false; };
    }
    request('/api/v1/assistant/greeting')
      .then(({ data }) => {
        if (!alive) return;
        const label = data.role_label || 'Citizen';
        setRoleLabel(label);
        setMessages([{
          role: 'assistant',
          content: data.message,
          structured: { title: data.title, summary: data.message, steps: [], sections: [], do_not: [], next_questions: data.suggested_prompts || [] },
          suggested_prompts: data.suggested_prompts || [],
        }]);
      })
      .catch(() => {
        if (!alive) return;
        setMessages([{ role: 'assistant', content: FALLBACK_GREETING.message }]);
      });
    return () => { alive = false; };
  }, [user]);

  useEffect(() => {
    if (!user || user.role === 'citizen') return undefined;
    let alive = true;
    let initialized = false;
    const poll = async () => {
      try {
        const dep = (user.department || 'administration').toLowerCase().includes('food') ? 'food-resources' : (user.department || 'administration').toLowerCase().replaceAll(' ', '-');
        const { data } = await request(`/api/v1/notifications?department=${encodeURIComponent(dep)}&user_id=${encodeURIComponent(user.id || '')}&limit=30`);
        if (!alive) return;
        const all = data.notifications || [];
        if (!initialized) { all.forEach(n => seenRef.current.add(n.notification_id)); initialized = true; return; }
        const fresh = all.filter(n => !seenRef.current.has(n.notification_id));
        fresh.forEach(n => seenRef.current.add(n.notification_id));
        if (fresh.length) {
          const newest = fresh[0];
          setNotice(newest);
          if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
            try { new Notification(newest.title || 'AEGIS notification', { body: newest.message || 'An operational update is available.' }); } catch { /* browser may block notification */ }
          }
        }
      } catch { /* notification polling must not interrupt page use */ }
    };
    poll();
    const timer = setInterval(poll, 15000);
    return () => { alive = false; clearInterval(timer); };
  }, [user]);

  const enableDesktopNotifications = async () => {
    if (typeof Notification === 'undefined') { setError('This browser does not support desktop notifications.'); return; }
    const permission = await Notification.requestPermission();
    setError(permission === 'granted' ? 'Desktop notifications enabled.' : 'Browser notification permission was not granted.');
  };

  const detectSosLocation = () => {
    if (!navigator.geolocation) { setError('GPS is unavailable. Enter latitude and longitude manually.'); return; }
    navigator.geolocation.getCurrentPosition((p) => setSosLocation({ latitude: String(p.coords.latitude), longitude: String(p.coords.longitude) }), () => setError('Location permission was not granted. Enter coordinates manually.'), { enableHighAccuracy: true, timeout: 10000 });
  };

  const submitTeamSos = async (e) => {
    e.preventDefault();
    const lat = Number(sosLocation.latitude), lng = Number(sosLocation.longitude);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) { setError('Enter valid GPS coordinates or detect your location.'); return; }
    setBusy(true); setError(''); setSosResult(null);
    try {
      const { data } = await request('/api/v1/sos', { method: 'POST', body: { latitude: lat, longitude: lng, description: sosDescription.trim() || 'Department team member requests emergency assistance.', emergency_type: sosType, reporter_id: user?.id || null } });
      setSosResult(data); setTeamSosOpen(false);
      setMessages(old => [...old, {
        role: 'assistant',
        content: `Team SOS ${data.sos?.request_id || ''} was received by AEGIS. This confirms receipt, not dispatch. ${data.ai_guidance?.message || ''}\n${(data.ai_guidance?.actions || []).map(x => `• ${x}`).join('\n')}`,
        structured: {
          title: `Team SOS ${data.sos?.request_id || ''} received`,
          summary: data.ai_guidance?.message || 'This confirms receipt, not dispatch.',
          steps: data.ai_guidance?.actions || [],
          sections: [{ heading: 'Precautions', items: data.ai_guidance?.precautions || [] }].filter(s => s.items.length),
          do_not: [],
          next_questions: [],
        },
      }]);
    } catch (err) { setError(err.message || 'Team SOS could not be submitted.'); }
    finally { setBusy(false); }
  };

  useEffect(() => {
    if (!(typeof window !== 'undefined' && 'speechSynthesis' in window)) return undefined;
    const refreshVoices = () => setAvailableVoices(window.speechSynthesis.getVoices() || []);
    refreshVoices();
    window.speechSynthesis.addEventListener?.('voiceschanged', refreshVoices);
    window.speechSynthesis.onvoiceschanged = refreshVoices;
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', refreshVoices);
      if (window.speechSynthesis.onvoiceschanged === refreshVoices) window.speechSynthesis.onvoiceschanged = null;
    };
  }, []);

  const speak = (text) => {
    if (!speakReplies) return;
    if (!('speechSynthesis' in window)) { setError('Speech playback is not supported by this browser. Try the latest Chrome or Edge.'); return; }
    const locale = SPEECH_LOCALES[voiceLanguage] || 'en-IN';
    const languagePrefix = locale.split('-')[0].toLowerCase();
    const voices = availableVoices.length ? availableVoices : window.speechSynthesis.getVoices();
    const voice = voices.find(item => item.lang?.toLowerCase() === locale.toLowerCase())
      || voices.find(item => item.lang?.toLowerCase().startsWith(`${languagePrefix}-`));
    if (!voice) {
      setError(`No ${locale} text-to-speech voice is installed or available in this browser. Install a ${voiceLanguage.toUpperCase()} speech voice in Windows Language settings, then restart Chrome/Edge. The answer is still available as text.`);
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = voice.lang || locale;
    utterance.voice = voice;
    utterance.rate = 0.95;
    utterance.onerror = () => setError(`The ${locale} voice could not play this answer. Please try another available voice or read the text response.`);
    window.speechSynthesis.speak(utterance);
  };

  const startVoice = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) { setError('Voice recognition is not supported by this browser. Try the latest Chrome or Edge, or type your question.'); return; }
    const recognition = new SpeechRecognition();
    recognition.lang = SPEECH_LOCALES[voiceLanguage] || 'en-IN';
    recognition.interimResults = false; recognition.continuous = false;
    recognition.onresult = (event) => { const spoken = event.results?.[0]?.[0]?.transcript || ''; setInput(spoken); setListening(false); };
    recognition.onerror = () => { setListening(false); setError('Could not recognize speech. Please try again or type your question.'); };
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition; setListening(true); setError(''); recognition.start();
  };

  const sendText = useCallback(async (raw) => {
    const text = (raw || '').trim();
    if (!text || busy) return;
    const next = [...messages, { role: 'user', content: text }];
    setMessages(next); setInput(''); setBusy(true); setError('');
    try {
      const path = user ? '/api/v1/assistant/chat' : '/api/v1/public/assistant/chat';
      const { data } = await request(path, {
        method: 'POST',
        body: {
          message: text,
          history: next.slice(-12).map(({ role, content }) => ({ role, content })),
          language: voiceLanguage,
          context: `${location.pathname}; role=${user?.role || 'guest'}; department=${user?.department || 'citizen'}`,
        },
      });
      if (data.role_label) setRoleLabel(data.role_label);
      const reply = data.answer || 'I could not prepare an answer. Please try again.';
      setMessages((old) => [...old, {
        role: 'assistant',
        content: reply,
        structured: data.structured || null,
        suggested_prompts: data.suggested_prompts || [],
        role_label: data.role_label,
      }]);
      speak(reply);
    } catch (err) {
      setError(err.message || 'Assistant is temporarily unavailable.');
      setMessages((old) => [...old, { role: 'assistant', content: 'I cannot reach the AEGIS assistant service right now. For immediate danger, use SOS and contact local emergency services (112). Please try again when the connection is restored.' }]);
    } finally { setBusy(false); }
  }, [busy, messages, user, voiceLanguage, location.pathname, speakReplies, availableVoices]);

  const send = async (e) => {
    e?.preventDefault();
    await sendText(input);
  };

  const askPrompt = (prompt) => { sendText(prompt); };

  return <div className="fixed bottom-5 right-5 z-[80]">
    {!open && notice && <button onClick={() => setOpen(true)} className="mb-2 block max-w-[min(20rem,calc(100vw-2rem))] rounded-xl border border-amber-200 bg-amber-50 p-3 text-left text-xs text-amber-950 shadow-lg"><b>{notice.title}</b><p className="mt-1 line-clamp-2">{notice.message}</p></button>}
    {open && <section className="mb-3 flex h-[min(40rem,calc(100vh-7rem))] w-[min(26rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl" aria-label="AEGIS conversational assistant">
      <header className="flex items-center gap-3 bg-[#10243A] px-4 py-3 text-white">
        <span className="rounded-xl bg-white/10 p-2"><Bot className="h-5 w-5" /></span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-bold">AEGIS {roleLabel} Assistant</p>
          <p className="text-xs text-slate-300">Role-aware guidance &amp; platform support</p>
        </div>
        <button onClick={() => setOpen(false)} className="rounded-lg p-1.5 hover:bg-white/10" aria-label="Close assistant"><X className="h-4 w-4" /></button>
      </header>
      <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-3" aria-live="polite">
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-2">
          <label className="text-[11px] font-semibold text-slate-600" htmlFor="aegis-chat-language">Reply language</label>
          <select id="aegis-chat-language" value={voiceLanguage} onChange={e => { setVoiceLanguage(e.target.value); setError(''); }} className="min-w-0 flex-1 rounded-lg border border-slate-200 px-2 py-1.5 text-xs">
            {[['en', 'English'], ['hi', 'हिन्दी'], ['mr', 'मराठी'], ['bn', 'বাংলা'], ['gu', 'ગુજરાતી'], ['pa', 'ਪੰਜਾਬੀ'], ['ta', 'தமிழ்'], ['te', 'తెలుగు'], ['kn', 'ಕನ್ನಡ'], ['ml', 'മലയാളം'], ['or', 'ଓଡ଼ିଆ'], ['as', 'অসমীয়া'], ['ur', 'اردو']].map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </select>
          <button type="button" onClick={() => setSpeakReplies(v => !v)} className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100" title={speakReplies ? 'Mute spoken answers' : 'Enable spoken answers'}>{speakReplies ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}</button>
          <span className="w-full text-[10px] text-slate-500">{availableVoices.some(v => v.lang?.toLowerCase().startsWith(`${(SPEECH_LOCALES[voiceLanguage] || 'en-IN').split('-')[0].toLowerCase()}-`)) ? 'Voice available for selected language' : 'Selected-language voice depends on browser/Windows voice installation'}</span>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-100 bg-teal-50 p-2.5 text-[11px] text-teal-900">
          <span><ShieldCheck className="mr-1 inline h-3.5 w-3.5" />AI guidance is informational; it does not dispatch teams.</span>
          {user && user.role !== 'citizen' && <button onClick={enableDesktopNotifications} className="font-semibold underline">Enable desktop alerts</button>}
        </div>
        {notice && <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950"><b>New notification: {notice.title}</b><p className="mt-1">{notice.message}</p></div>}
        {user && user.role !== 'citizen' && <div className="rounded-xl border border-red-200 bg-red-50 p-3">
          <div className="flex items-center justify-between gap-2"><div><b className="text-xs text-red-900">Team member emergency?</b><p className="text-[11px] text-red-800">Raise an SOS from any department page.</p></div><button onClick={() => setTeamSosOpen(v => !v)} className="rounded-lg bg-red-600 px-3 py-2 text-xs font-bold text-white">{teamSosOpen ? 'Close' : 'Team SOS'}</button></div>
          {teamSosOpen && <form onSubmit={submitTeamSos} className="mt-3 space-y-2">
            <select value={sosType} onChange={e => setSosType(e.target.value)} className="w-full rounded-lg border border-red-200 bg-white px-2 py-2 text-xs">
              <option value="medical">Medical emergency / injury</option><option value="fire">Fire / smoke</option><option value="flood">Flood / rising water</option><option value="earthquake">Earthquake / collapse</option><option value="road accident">Road accident</option><option value="security threat">Security threat</option><option value="other">Other emergency</option>
            </select>
            <textarea value={sosDescription} onChange={e => setSosDescription(e.target.value)} rows={2} placeholder="Describe the emergency and immediate risk" className="w-full rounded-lg border border-red-200 bg-white px-2 py-2 text-xs" />
            <div className="grid grid-cols-2 gap-2"><input value={sosLocation.latitude} onChange={e => setSosLocation(v => ({ ...v, latitude: e.target.value }))} placeholder="Latitude" className="min-w-0 rounded-lg border border-red-200 px-2 py-2 text-xs" /><input value={sosLocation.longitude} onChange={e => setSosLocation(v => ({ ...v, longitude: e.target.value }))} placeholder="Longitude" className="min-w-0 rounded-lg border border-red-200 px-2 py-2 text-xs" /></div>
            <button type="button" onClick={detectSosLocation} className="text-xs font-semibold text-red-800 underline">Detect current location</button>
            <button disabled={busy} className="w-full rounded-lg bg-red-600 px-3 py-2 text-xs font-bold text-white">{busy ? 'Sending SOS…' : 'Submit team SOS'}</button>
          </form>}
        </div>}
        {sosResult?.sos && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-950"><b>SOS received: {sosResult.sos.request_id}</b><p className="mt-1">Response receipt is not confirmation of dispatch.</p></div>}
        {messages.map((m, i) => <div key={i} className={`max-w-[94%] rounded-2xl px-3 py-2.5 ${m.role === 'user' ? 'ml-auto bg-[#0D9488] text-white' : 'mr-auto border border-slate-200 bg-white text-slate-800'}`}>
          {m.role === 'user'
            ? <p className="whitespace-pre-wrap text-sm leading-relaxed">{m.content}</p>
            : <AssistantAnswer message={m} onPrompt={askPrompt} compact />}
        </div>)}
        {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle className="h-4 w-4 animate-spin" />Preparing an answer…</div>}
        {error && <p className="text-xs text-red-600">{error}</p>}<div ref={endRef} />
      </div>
      <form onSubmit={send} className="flex items-center gap-2 border-t border-slate-200 bg-white p-3">
        <button type="button" onClick={startVoice} disabled={busy} className={`rounded-xl p-2.5 text-white ${listening ? 'bg-red-600' : 'bg-slate-700'}`} title={listening ? 'Listening…' : 'Speak your question'} aria-label="Speak your question"><Mic className="h-4 w-4" /></button>
        <input value={input} onChange={e => setInput(e.target.value)} maxLength={5000} placeholder="Ask AEGIS anything…" className="min-w-0 flex-1 rounded-xl border border-slate-300 px-3 py-2.5 text-sm outline-none focus:border-teal-600" />
        <button disabled={!input.trim() || busy} className="rounded-xl bg-[#0D9488] p-2.5 text-white disabled:opacity-40" aria-label="Send message"><Send className="h-4 w-4" /></button>
      </form>
    </section>}
    <button type="button" onClick={() => setOpen(v => !v)} aria-expanded={open} aria-label={open ? 'Close AEGIS assistant' : 'Open AEGIS assistant'} className="ml-auto flex h-14 w-14 items-center justify-center rounded-full bg-[#0D9488] text-white shadow-xl ring-4 ring-white transition hover:scale-105 hover:bg-[#0F766E]">{open ? <X className="h-6 w-6" /> : <><Bot className="h-7 w-7" /><Sparkles className="absolute mb-8 ml-8 h-3.5 w-3.5" /></>}</button>
  </div>;
}
