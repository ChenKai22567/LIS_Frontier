'use client';

import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ExclamationCircleIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useApp } from '@/components/AppProviders';
import { request } from '@/lib/api';

type Field = 'email' | 'code' | 'password';
type Errors = Partial<Record<Field, string>>;

function FieldError({ field, message }: { field: Field; message?: string }) {
  if (!message) return null;
  return <span id={`reader-${field}-error`} className="reader-error" role="alert">
    <ExclamationCircleIcon className="h-4 w-4 shrink-0" />{message}
  </span>;
}

type Mode = 'login' | 'register' | 'reset';
type Step = 'email' | 'verify' | 'password';
type Notice = 'invalidCode' | 'invalidLogin' | 'rateLimit' | 'mailError' | 'accountError' | 'saveFailed' | 'resetDone' | 'resendDone';

export function ReaderDialog({ email, close, signedIn, signOut }: {
  email: string | null; close: () => void; signedIn: (email: string) => Promise<void>; signOut: () => Promise<void>;
}) {
  const { t, locale } = useApp();
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<Mode>('login');
  const [step, setStep] = useState<Step>('email');
  const [address, setAddress] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [grant, setGrant] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [wait, setWait] = useState(0);
  useEffect(() => {
    const el = dialog.current;
    const opener = document.activeElement;
    el?.showModal();
    return () => {
      el?.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => { dialog.current?.querySelector<HTMLInputElement>('input:not([readonly])')?.focus(); }, [mode, step]);
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait(n => n - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);
  function fieldProps(field: Field) {
    return {
      name: field,
      'aria-invalid': Boolean(errors[field]),
      'aria-describedby': errors[field] ? `reader-${field}-error` : undefined,
    };
  }
  function clearError(field: Field) {
    setErrors(current => ({ ...current, [field]: undefined }));
    setNotice(null);
  }
  function showErrors(next: Errors) {
    setErrors(next);
    setNotice(null);
    const first = Object.keys(next)[0];
    // Wait for the disabled fieldset to be re-enabled after an API error.
    requestAnimationFrame(() => dialog.current?.querySelector<HTMLInputElement>(`input[name="${first}"]`)?.focus());
  }
  function switchMode(next: Mode) {
    setErrors({});
    setMode(next); setStep('email'); setPassword(''); setCode(''); setGrant(''); setWait(0); setNotice(null);
  }
  async function sendCode() {
    await request('/auth/code', undefined, 'POST', { email: address, purpose: mode, locale });
    setStep('verify'); setWait(60); setCode(''); setErrors({});
  }
  async function perform(action: () => Promise<void>) {
    setBusy(true); setNotice(null);
    try { await action(); }
    catch (err) {
      const key: Record<string, Notice> = { invalid_code: 'invalidCode', credentials: 'invalidLogin', rate_limit: 'rateLimit',
        mail_unavailable: 'mailError', save_failed: 'saveFailed' };
      const reason = (err as Error).message;
      if (reason === 'invalid_code' && step === 'verify') showErrors({ code: t.invalidCode });
      else if (reason === 'request_failed_422' && step === 'email') showErrors({ email: t.emailFormat });
      else setNotice(key[reason] || 'accountError');
      if (step === 'password' && (err as Error).message === 'invalid_code') { setStep('email'); setGrant(''); }
    } finally { setBusy(false); }
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const invalid: Errors = {};
    if (!email) {
      if (!address.trim()) invalid.email = t.emailRequired;
      else if (!/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/.test(address.trim()) ||
               dialog.current?.querySelector<HTMLInputElement>('input[type=email]')?.validity.typeMismatch) {
        invalid.email = t.emailFormat;
      }
      if (step === 'verify' && !/^[0-9]{6}$/.test(code)) invalid.code = t.codeFormat;
      if (mode === 'login' || step === 'password') {
        if (!password) invalid.password = t.passwordRequired;
        else if (mode !== 'login' && Array.from(password).length < 8) invalid.password = t.passwordLength;
      }
    }
    if (Object.keys(invalid).length) { showErrors(invalid); return; }
    setErrors({});
    await perform(async () => {
      if (email) { await signOut(); return; }
      if (mode === 'login') {
        const reader = await request<{ email: string }>('/auth/login', undefined, 'POST', { email: address, password });
        await signedIn(reader.email);
      } else if (step === 'email') await sendCode();
      else if (step === 'verify') {
        const result = await request<{ grant: string }>('/auth/verify', undefined, 'POST', { email: address, purpose: mode, code });
        setGrant(result.grant); setStep('password');
      } else if (mode === 'register') {
        const reader = await request<{ email: string }>('/auth/register', undefined, 'POST', { email: address, grant, password });
        await signedIn(reader.email);
      } else {
        await request('/auth/reset', undefined, 'POST', { email: address, grant, password });
        switchMode('login'); setNotice('resetDone');
      }
    });
  }
  const title = email ? t.account : t[mode];
  const submitLabel = email ? t.logout : mode === 'login' ? t.login : step === 'email' ? t.sendCode
    : step === 'verify' ? t.verify : mode === 'register' ? t.createAccount : t.setPassword;
  return <dialog ref={dialog} aria-labelledby="reader-title" className="reader-dialog" onCancel={e => { e.preventDefault(); if (!busy) close(); }}>
    <div className="flex items-center justify-between gap-3">
      <h2 id="reader-title" className="font-serif text-2xl font-semibold text-primary">{title}</h2>
      <button type="button" disabled={busy} className="icon-button" aria-label={t.closeDialog} onClick={close}><XMarkIcon className="h-4 w-4" /></button>
    </div>
    <form noValidate onSubmit={submit} className="mt-5">
      <fieldset disabled={busy} className="grid min-w-0 gap-4">
        {email ? <p className="break-all text-sm">{email}</p> : <>
          <label className="grid gap-1.5 text-sm">{t.email}
            <input {...fieldProps("email")} aria-label={t.email} autoComplete="email" type="email" required maxLength={320} readOnly={step !== 'email'} className="control"
              value={address} onChange={e => { setAddress(e.target.value); clearError('email'); }} />
            <FieldError field="email" message={errors.email} />
          </label>
          {step === 'verify' && <label className="grid gap-1.5 text-sm">{t.code}
            <input {...fieldProps("code")} aria-label={t.code} className="control tracking-widest" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
              required value={code} onChange={e => { setCode(e.target.value); clearError('code'); }} />
            <FieldError field="code" message={errors.code} />
            <span className="text-xs text-neutral-500">{t.codeHint}</span>
          </label>}
          {(mode === 'login' || step === 'password') && <label className="grid gap-1.5 text-sm">{mode === 'login' ? t.password : t.newPassword}
            <input {...fieldProps("password")} aria-label={mode === 'login' ? t.password : t.newPassword} className="control" type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required
              minLength={mode === 'login' ? 1 : 8} maxLength={256} value={password} onChange={e => { setPassword(e.target.value); clearError('password'); }} />
            <FieldError field="password" message={errors.password} />
          </label>}
        </>}
        {notice && <p role="status" className="rounded-lg bg-neutral-100 px-3 py-2 text-sm text-primary">{t[notice]}</p>}
        <button className="reader-primary min-h-10 rounded-lg bg-accent px-4 text-sm font-medium disabled:opacity-60">{busy ? t.working : submitLabel}</button>
        {!email && <div className="reader-links flex flex-wrap items-center justify-between gap-2 text-sm">
          {mode === 'login' ? <>
            <button type="button" onClick={() => switchMode('register')}>{t.createAccount}</button>
            <button type="button" onClick={() => switchMode('reset')}>{t.reset}</button>
          </> : <>
            <button type="button" onClick={() => switchMode('login')}>{t.backLogin}</button>
            {step === 'verify' && <button type="button" disabled={wait > 0} className="disabled:text-neutral-500"
              onClick={() => perform(async () => { await sendCode(); setNotice('resendDone'); })}>{t.resend}{wait > 0 && ` (${wait}s)`}</button>}
          </>}
        </div>}
      </fieldset>
    </form>
  </dialog>;
}
