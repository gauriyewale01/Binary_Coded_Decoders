import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { authService } from '@/services/authService';
import { setAuthTokenProvider } from '@/services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    authService.restore().then((s) => setSession(s)).finally(() => setLoading(false));
  }, []);

  // Register synchronously during render (not in an effect) so child pages that
  // fetch on mount never send an unauthenticated first request after reload.
  setAuthTokenProvider(() => authService.getToken(session));

  const signIn = useCallback(async (args) => { const s = await authService.signIn(args); setSession(s); return s; }, []);
  const signUp = useCallback(async (args) => { const s = await authService.signUp(args); if (!s?.pending) setSession(s); return s; }, []);
  const signOut = useCallback(async () => { await authService.signOut(); setSession(null); }, []);
  const updateProfile = useCallback(async (changes) => {
    const s = await authService.updateProfile(session, changes);
    setSession(s);
  }, [session]);

  const getToken = useCallback(async () => authService.getToken(session), [session]);

  const value = useMemo(() => ({
    user: session?.user || null,
    role: session?.user?.role || null,
    loading, signIn, signUp, signOut, updateProfile, getToken,
  }), [session, loading, signIn, signUp, signOut, updateProfile, getToken]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};
