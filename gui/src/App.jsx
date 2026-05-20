import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Keycloak from 'keycloak-js';
import {
  Download,
  Eye,
  FileKey2,
  ImageUp,
  KeyRound,
  Lock,
  LogIn,
  LogOut,
  RefreshCw,
  Share2,
  Shield,
  Upload,
  UserRound,
} from 'lucide-react';
import './styles.css';

const apiBase = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8080';
const kcConfig = {
  url: import.meta.env.VITE_KEYCLOAK_URL || 'http://localhost:8081',
  realm: import.meta.env.VITE_KEYCLOAK_REALM || 'kryptok',
  clientId: import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'kryptok-gui',
};
const appRedirectUri = `${window.location.origin}/gui/`;

function profileFromToken(kc) {
  const parsed = kc.tokenParsed || {};
  return {
    username: parsed.preferred_username || parsed.name || parsed.email || parsed.sub || 'session',
    email: parsed.email || null,
    sub: parsed.sub || null,
  };
}

function App() {
  const kcRef = useRef(null);
  const [auth, setAuth] = useState({ ready: false, authenticated: false, token: null, profile: null });
  const [activeTask, setActiveTask] = useState('tokenize');
  const [mode, setMode] = useState('anonimo');
  const [ttlValue, setTtlValue] = useState(1);
  const [ttlUnit, setTtlUnit] = useState('hours');
  const [allowed, setAllowed] = useState('');
  const [file, setFile] = useState(null);
  const [opId, setOpId] = useState('');
  const [tx, setTx] = useState(null);
  const [imageUrl, setImageUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [recoverFile, setRecoverFile] = useState(null);

  useEffect(() => {
    let mounted = true;
    const kc = new Keycloak(kcConfig);
    kcRef.current = kc;

    async function publish(nextAuthenticated = Boolean(kc.authenticated)) {
      if (!mounted) return;
      if (!nextAuthenticated) {
        setAuth({ ready: true, authenticated: false, token: null, profile: null });
        return;
      }
      let profile = profileFromToken(kc);
      try {
        const loaded = await kc.loadUserProfile();
        profile = { ...profile, ...loaded, username: loaded.username || profile.username };
      } catch {
        // The JWT is enough for Kryptok. Profile loading can fail depending on realm client settings.
      }
      if (mounted) {
        setAuth({ ready: true, authenticated: true, token: kc.token || null, profile });
      }
    }

    kc.onAuthSuccess = () => publish(true);
    kc.onAuthRefreshSuccess = () => publish(Boolean(kc.authenticated));
    kc.onAuthLogout = () => publish(false);
    kc.onTokenExpired = () => {
      kc.updateToken(30).then(() => publish(Boolean(kc.authenticated))).catch(() => publish(false));
    };

    kc.init({ pkceMethod: 'S256', checkLoginIframe: false }).then((authenticated) => {
      publish(authenticated);
    }).catch(() => setAuth({ ready: true, authenticated: false, token: null, profile: null }));

    const timer = window.setInterval(() => {
      if (!kc.authenticated) return;
      kc.updateToken(60).then(() => publish(Boolean(kc.authenticated))).catch(() => publish(false));
    }, 30000);

    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!opId) return undefined;
    const timer = setInterval(() => refreshStatus(opId), 1600);
    refreshStatus(opId);
    return () => clearInterval(timer);
  }, [opId, auth.token]);

  const headers = useMemo(() => {
    return auth.token ? { Authorization: `Bearer ${auth.token}` } : {};
  }, [auth.token]);

  async function login() {
    await kcRef.current?.login({ redirectUri: appRedirectUri });
  }

  async function logout() {
    await kcRef.current?.logout({ redirectUri: appRedirectUri });
  }

  async function refreshStatus(id = opId) {
    if (!id) return;
    const res = await fetch(`${apiBase}/v1/tokenizations/${id}`, { headers });
    if (!res.ok) return;
    const data = await res.json();
    setTx(data);
    if (data.state === 'Done') {
      await loadImage(id);
    }
  }

  async function loadImage(id = opId) {
    const res = await fetch(`${apiBase}/v1/tokenizations/${id}/image`, { headers });
    if (!res.ok) return;
    const blob = await res.blob();
    setImageUrl(URL.createObjectURL(blob));
  }

  async function submitUpload(event) {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setMessage('');
    const body = new FormData();
    body.append('file', file);
    body.append('mode', mode);
    body.append('ttl_value', String(ttlValue));
    body.append('ttl_unit', ttlUnit);
    body.append('allowed_subjects', allowed);
    const res = await fetch(`${apiBase}/v1/tokenizations`, { method: 'POST', headers, body });
    const data = await res.json().catch(() => ({}));
    setBusy(false);
    if (!res.ok) {
      setMessage(data.detail || 'Upload failed');
      return;
    }
    setOpId(data.op_id);
    setTx(data);
  }

  async function recover(event) {
    event.preventDefault();
    if (!recoverFile) return;
    setBusy(true);
    setMessage('');
    const body = new FormData();
    body.append('image', recoverFile);
    const res = await fetch(`${apiBase}/v1/recover`, { method: 'POST', headers, body });
    setBusy(false);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      setMessage(err.detail || 'Recovery failed');
      return;
    }
    const blob = await res.blob();
    const disposition = res.headers.get('content-disposition') || '';
    const match = disposition.match(/filename="([^"]+)"/);
    const name = match?.[1] || 'kryptok-recovered.bin';
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
    setMessage(`Recovered ${name}`);
  }

  async function saveShares() {
    if (!opId) return;
    const allowed_subjects = allowed.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
    const res = await fetch(`${apiBase}/v1/tokenizations/${opId}/shares`, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ allowed_subjects }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setMessage(data.detail || 'Share update failed');
      return;
    }
    setTx(data);
    setMessage('Shares updated');
  }

  const status = tx?.state || 'Idle';
  const username = auth.profile?.username || auth.profile?.email || 'session';
  const isTokenize = activeTask === 'tokenize';

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <Shield size={26} />
          <span>Kryptok</span>
        </div>
        <div className="identity">
          {auth.authenticated ? (
            <>
              <UserRound size={18} />
              <span>{username}</span>
              <button className="iconButton" onClick={logout} title="Logout"><LogOut size={18} /></button>
            </>
          ) : (
            <button className="primary compact" onClick={login} disabled={!auth.ready}><LogIn size={18} />Login</button>
          )}
        </div>
      </header>

      <section className="statusBand">
        <div>
          <span className="label">State</span>
          <strong>{status}</strong>
        </div>
        <div>
          <span className="label">Operation</span>
          <strong>{opId || 'none'}</strong>
        </div>
        <div>
          <span className="label">Session</span>
          <strong>{auth.authenticated ? username : 'anonimo'}</strong>
        </div>
        <button className="iconButton" onClick={() => refreshStatus()} title="Refresh"><RefreshCw size={18} /></button>
      </section>

      <section className="taskCenter">
        <div className="toolTabs" role="tablist" aria-label="Kryptok workflows">
          <button type="button" className={isTokenize ? 'active' : ''} onClick={() => setActiveTask('tokenize')} role="tab" aria-selected={isTokenize}>
            <FileKey2 size={18} />Tokenizar
          </button>
          <button type="button" className={!isTokenize ? 'active' : ''} onClick={() => setActiveTask('recover')} role="tab" aria-selected={!isTokenize}>
            <ImageUp size={18} />Destokenizar
          </button>
        </div>

        <div className="taskStage">
          {isTokenize ? (
            <form className="panel taskPanel tokenizePanel" onSubmit={submitUpload}>
              <h2><FileKey2 size={20} />Tokenizar</h2>
              <label className="fieldLabel">Archivo</label>
              <label className="drop largeDrop tokenizeDrop">
                <Upload size={42} />
                <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                <span>{file?.name || 'Seleccionar archivo'}</span>
              </label>
              <label className="fieldLabel">Modo</label>
              <div className="segmented">
                <button type="button" className={mode === 'anonimo' ? 'active' : ''} onClick={() => setMode('anonimo')}>Anonimo</button>
                <button type="button" className={mode === 'private' ? 'active' : ''} onClick={() => setMode('private')} disabled={!auth.authenticated}><Lock size={15} />Privado</button>
              </div>
              <label className="fieldLabel">TTL</label>
              <div className="row">
                <input type="number" min="1" value={ttlValue} onChange={(e) => setTtlValue(e.target.value)} />
                <select value={ttlUnit} onChange={(e) => setTtlUnit(e.target.value)}>
                  <option value="seconds">seconds</option>
                  <option value="minutes">minutes</option>
                  <option value="hours">hours</option>
                  <option value="days">days</option>
                </select>
              </div>
              {mode === 'private' && (
                <div className="privateShareBlock">
                  <label className="fieldLabel">Compartir</label>
                  <textarea value={allowed} onChange={(e) => setAllowed(e.target.value)} placeholder="alice, bob, user-sub" />
                  {opId && (
                    <button type="button" className="secondaryAction" disabled={!auth.authenticated} onClick={saveShares}><Share2 size={18} />Guardar permisos</button>
                  )}
                </div>
              )}
              <button className="primary taskAction" disabled={busy || !file}><KeyRound size={18} />Tokenizar</button>
            </form>
          ) : (
            <form className="panel taskPanel recoverPanel" onSubmit={recover}>
              <h2><ImageUp size={20} />Destokenizar</h2>
              <label className="fieldLabel">Imagen token</label>
              <label className="drop largeDrop recoverDrop">
                <ImageUp size={42} />
                <input type="file" accept="image/*" onChange={(e) => setRecoverFile(e.target.files?.[0] || null)} />
                <span>{recoverFile?.name || 'Seleccionar imagen'}</span>
              </label>
              <button className="primary taskAction recoverAction" disabled={busy || !recoverFile}><Download size={18} />Destokenizar</button>
            </form>
          )}
        </div>
      </section>

      <section className="secondaryGrid">
        <section className="panel preview">
          <h2><Eye size={20} />Imagen generada</h2>
          {imageUrl ? <img src={imageUrl} alt="Kryptok token carrier" /> : <div className="emptyImage"><ImageUp size={42} /></div>}
          {imageUrl && <a className="primary" href={imageUrl} download={`kryptok-${opId}.png`}><Download size={18} />Descargar PNG</a>}
        </section>

        <section className="panel operationPanel">
          <h2><Shield size={20} />Operacion</h2>
          <div className="metricList">
            <div><span className="label">Modo</span><strong>{tx?.mode || mode}</strong></div>
            <div><span className="label">Archivo</span><strong>{tx?.original_filename || file?.name || 'pendiente'}</strong></div>
            <div><span className="label">Expira</span><strong>{tx?.expires_at_epoch ? new Date(tx.expires_at_epoch).toLocaleString() : `${ttlValue} ${ttlUnit}`}</strong></div>
          </div>
          <button className="secondaryAction" disabled={!opId} onClick={() => refreshStatus()}><RefreshCw size={18} />Actualizar estado</button>
        </section>
      </section>

      {message && <div className="toast">{message}</div>}
    </main>
  );
}

createRoot(document.getElementById('root')).render(<App />);
