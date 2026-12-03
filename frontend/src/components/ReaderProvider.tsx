'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { BookmarkIcon, UserCircleIcon } from '@heroicons/react/24/outline';
import { BookmarkIcon as FilledBookmark } from '@heroicons/react/24/solid';
import { useApp } from '@/components/AppProviders';
import { ReaderDialog } from '@/components/ReaderDialog';
import { request } from '@/lib/api';

type Reader = { email: string | null };
interface ReaderState {
  email: string | null;
  ready: boolean;
  revision: number;
  open: (paperId?: string) => void;
  changeFavorite: (id: string, saved: boolean) => Promise<void>;
  refresh: () => Promise<void>;
}

const Context = createContext<ReaderState | null>(null);
export function useReader() {
  const reader = useContext(Context);
  if (!reader) throw new Error('Missing ReaderProvider');
  return reader;
}

export function ReaderProvider({ children }: { children: ReactNode }) {
  const [email, setEmail] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [revision, setRevision] = useState(0);
  // undefined closes the dialog; a paper UUID records the guest's save action.
  const [pending, setPending] = useState<string | null | undefined>();
  const seq = useRef(0);
  const channel = useRef<BroadcastChannel | null>(null);
  const refresh = useCallback(async () => {
    const id = ++seq.current;
    try {
      const me = await request<Reader>('/auth/me');
      if (id === seq.current) {
        setEmail(me.email);
        setRevision(n => n + 1);
      }
    } catch {
      if (id === seq.current) setEmail(null);
    } finally {
      if (id === seq.current) setReady(true);
    }
  }, []);
  useEffect(() => {
    void refresh();
    window.addEventListener('focus', refresh);
    if (typeof BroadcastChannel !== 'undefined') {
      channel.current = new BroadcastChannel('lis-reader');
      channel.current.onmessage = refresh;
    }
    return () => { window.removeEventListener('focus', refresh); channel.current?.close(); };
  }, [refresh]);

  const changeFavorite = async (id: string, saved: boolean) => {
    await request('/me/favorites/' + encodeURIComponent(id), undefined, saved ? 'PUT' : 'DELETE');
    setRevision(n => n + 1);
    channel.current?.postMessage('changed');
  };
  const signedIn = async (address: string) => {
    ++seq.current;
    setEmail(address);
    if (pending) {
      try { await changeFavorite(pending, true); }
      catch { setRevision(n => n + 1); throw new Error('save_failed'); }
    }
    channel.current?.postMessage('changed');
    setPending(undefined);
  };
  const signOut = async () => {
    await request('/auth/logout', undefined, 'POST');
    ++seq.current;
    setEmail(null);
    setPending(undefined);
    channel.current?.postMessage('changed');
  };
  return <Context.Provider value={{ email, ready, revision, open: (id) => setPending(id || null), changeFavorite, refresh }}>
    {children}
    {pending !== undefined && <ReaderDialog email={email} close={() => setPending(undefined)} signedIn={signedIn} signOut={signOut} />}
  </Context.Provider>;
}

export function AccountButton() {
  const { email, open, ready } = useReader();
  const { t } = useApp();
  const label = email ? t.account : t.login;
  return <button type="button" disabled={!ready} className="header-control" onClick={() => open()} aria-label={label} title={label}>
    <UserCircleIcon className="h-4 w-4" />
    <span className="header-control-label hidden min-[375px]:inline">{label}</span>
  </button>;
}

export function FavoriteButton({ id, saved, onSaved }: { id: string; saved: boolean; onSaved: (v: boolean) => void }) {
  const { email, ready, open, changeFavorite, refresh } = useReader();
  const { t } = useApp();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const active = Boolean(email && saved);
  const Icon = active ? FilledBookmark : BookmarkIcon;
  const click = async () => {
    if (!email) { open(id); return; }
    setBusy(true);
    setFailed(false);
    try {
      await changeFavorite(id, !active);
      onSaved(!active);
    } catch (error) {
      if ((error as Error).message === 'unauthorized') { await refresh(); open(id); }
      else setFailed(true);
    } finally { setBusy(false); }
  };
  return <>
    <button type="button" disabled={busy || !ready} aria-pressed={active} onClick={click} className={`action-button ${active ? '!text-accent hover:!text-white' : ''}`}>
      <Icon />{active ? t.saved : t.favorite}
    </button>
    {failed && <span role="alert" className="text-xs text-neutral-600">{t.accountError}</span>}
  </>;
}
