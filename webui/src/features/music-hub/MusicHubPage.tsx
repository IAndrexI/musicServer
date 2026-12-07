import React, { useEffect, useState } from 'react';

type TabKey = 'soulseek' | 'preferences' | 'jellyfin' | 'symfonium';

interface SoulseekStatus {
  enabled: boolean;
  binary_found: boolean;
  running: boolean;
  connected: boolean;
  soulseek_logged_in: boolean;
  username: string;
  has_password: boolean;
  port: number;
  listen_port: number;
  share_library: boolean;
  uptime_seconds: number;
  last_error: string;
  logs_tail: string[];
}

interface PreferenceStatus {
  sources_configured: Record<string, boolean>;
  config: {
    listenbrainz_username: string;
    lastfm_username: string;
    youtube_playlists: string[];
    spotify_playlists: string[];
    auto_download: boolean;
    max_downloads_per_run: number;
    interval_hours: number;
    schedule_enabled: boolean;
  };
  total_saved_tracks: number;
}

interface JellyfinConfig {
  preset: string;
  presets: Record<string, string>;
  library_root: string;
  examples: Record<string, string>;
}

interface SymfoniumStatus {
  jellyfin_url: string;
  jellyfin_reachable: boolean;
  jellyfin_server_name: string;
  jellyfin_qr_svg: string;
  subsonic_url: string;
  subsonic_qr_svg: string;
  watch_config: {
    playlist_name: string;
    max_tracks: number;
    max_size_mb: number;
    target_bitrate_kbps: number;
  };
}

export function MusicHubPage() {
  const [tab, setTab] = useState<TabKey>('soulseek');
  const [message, setMessage] = useState<string>('');

  const [slsk, setSlsk] = useState<SoulseekStatus | null>(null);
  const [slskUser, setSlskUser] = useState('');
  const [slskPass, setSlskPass] = useState('');
  const [slskPort, setSlskPort] = useState(50300);

  const [pref, setPref] = useState<PreferenceStatus | null>(null);
  const [lbUser, setLbUser] = useState('');
  const [lfmUser, setLfmUser] = useState('');
  const [lfmKey, setLfmKey] = useState('');
  const [ytUrls, setYtUrls] = useState('');
  const [spUrls, setSpUrls] = useState('');
  const [autoDl, setAutoDl] = useState(true);

  const [jfCfg, setJfCfg] = useState<JellyfinConfig | null>(null);
  const [jfScan, setJfScan] = useState<Record<string, unknown> | null>(null);

  const [symf, setSymf] = useState<SymfoniumStatus | null>(null);
  const [qcCode, setQcCode] = useState<string>('');

  async function refreshAll() {
    try {
      const [sRes, pRes, jRes, wRes] = await Promise.all([
        fetch('/api/embedded-soulseek/status'),
        fetch('/api/preferences/status'),
        fetch('/api/jellyfin-paths/config'),
        fetch('/api/symfonium/status'),
      ]);
      if (sRes.ok) {
        const s = (await sRes.json()) as SoulseekStatus;
        setSlsk(s);
        setSlskUser(s.username || '');
        setSlskPort(s.listen_port || 50300);
      }
      if (pRes.ok) {
        const p = (await pRes.json()) as PreferenceStatus;
        setPref(p);
        setLbUser(p.config.listenbrainz_username || '');
        setLfmUser(p.config.lastfm_username || '');
        setYtUrls((p.config.youtube_playlists || []).join('\n'));
        setSpUrls((p.config.spotify_playlists || []).join('\n'));
        setAutoDl(Boolean(p.config.auto_download));
      }
      if (jRes.ok) setJfCfg((await jRes.json()) as JellyfinConfig);
      if (wRes.ok) setSymf((await wRes.json()) as SymfoniumStatus);
    } catch {
      setMessage('Could not reach ProtuSound backend API.');
    }
  }

  useEffect(() => {
    void refreshAll();
  }, []);

  async function saveSoulseek(e: React.FormEvent) {
    e.preventDefault();
    const res = await fetch('/api/embedded-soulseek/configure', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: slskUser, password: slskPass, listen_port: slskPort, enabled: true }),
    });
    if (res.ok) {
      setSlsk((await res.json()) as SoulseekStatus);
      setSlskPass('');
      setMessage('Integrated Soulseek configuration saved.');
    }
  }

  async function savePreferences(e: React.FormEvent) {
    e.preventDefault();
    const res = await fetch('/api/preferences/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        listenbrainz_username: lbUser,
        lastfm_username: lfmUser,
        lastfm_api_key: lfmKey || undefined,
        youtube_playlists: ytUrls.split('\n').map((s) => s.trim()).filter(Boolean),
        spotify_playlists: spUrls.split('\n').map((s) => s.trim()).filter(Boolean),
        auto_download: autoDl,
      }),
    });
    if (res.ok) {
      setPref((await res.json()) as PreferenceStatus);
      setMessage('4-source preference settings saved.');
    }
  }

  async function runPrefSync() {
    const res = await fetch('/api/preferences/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dry_run: false }),
    });
    if (res.ok) {
      const data = await res.json();
      setMessage(`Synced ${data.total_tracks} tracks (${data.queued_count} queued to Soulseek).`);
      void refreshAll();
    }
  }

  async function previewJellyfinPaths() {
    const res = await fetch('/api/jellyfin-paths/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    if (res.ok) setJfScan(await res.json());
  }

  async function applyJellyfinPaths() {
    const res = await fetch('/api/jellyfin-paths/apply', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    if (res.ok) {
      const data = await res.json();
      setJfScan(data);
      setMessage(`Formatted ${data.moved_count} files for Jellyfin.`);
    }
  }

  async function syncWatchPlaylist() {
    const res = await fetch('/api/symfonium/sync-playlist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    if (res.ok) {
      const data = await res.json();
      setMessage(`Updated "${data.playlist_name}" (${data.track_count} tracks, ~${data.estimated_size_mb} MB).`);
    }
  }

  async function startQuickConnect() {
    const res = await fetch('/api/symfonium/jellyfin-quick-connect', { method: 'POST' });
    if (res.ok) {
      const data = await res.json();
      if (data.ok) setQcCode(data.code);
      else setMessage(`Quick Connect error: ${data.error}`);
    }
  }

  return (
    <div style={{ padding: '1.5rem', maxWidth: 1100, margin: '0 auto', color: '#e2e8f0' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem', marginBottom: '0.25rem' }}>
        <img src="/static/protusound-logo.png" alt="ProtuSound" style={{ width: 42, height: 42, borderRadius: 8 }} />
        <h1 style={{ fontSize: '1.75rem', fontWeight: 700, margin: 0 }}>ProtuSound Hub</h1>
      </div>
      <p style={{ color: '#94a3b8', marginBottom: '1rem' }}>
        2-Service Stack: Jellyfin + ProtuSound (Integrated Soulseek, 4-Source Taste Sync &amp; Symfonium Galaxy Watch)
      </p>

      {message && (
        <div role="status" style={{ padding: '0.75rem 1rem', background: '#1e293b', border: '1px solid #38bdf8', borderRadius: 8, marginBottom: '1rem' }}>
          {message}
        </div>
      )}

      <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.25rem', flexWrap: 'wrap' }}>
        {([
          ['soulseek', 'Integrated Soulseek'],
          ['preferences', '4-Source Taste Sync'],
          ['jellyfin', 'Jellyfin Paths'],
          ['symfonium', 'Symfonium & Galaxy Watch'],
        ] as [TabKey, string][]).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            style={{
              padding: '0.5rem 1rem',
              borderRadius: 6,
              border: '1px solid #334155',
              background: tab === key ? '#0284c7' : '#0f172a',
              color: '#f8fafc',
              cursor: 'pointer',
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'soulseek' && (
        <section style={{ background: '#0f172a', padding: '1.25rem', borderRadius: 10, border: '1px solid #1e293b' }}>
          <h2>Integrated Soulseek (slskd)</h2>
          <p style={{ color: '#94a3b8' }}>
            Status: {slsk?.running ? 'Running' : 'Stopped'} · Binary: {slsk?.binary_found ? 'Installed' : 'Missing'} · Login:{' '}
            {slsk?.soulseek_logged_in ? 'Connected' : 'Pending'}
          </p>
          <form onSubmit={saveSoulseek} style={{ display: 'grid', gap: '0.75rem', maxWidth: 460, marginTop: '1rem' }}>
            <input placeholder="Soulseek Username" value={slskUser} onChange={(e) => setSlskUser(e.target.value)} />
            <input type="password" placeholder="Soulseek Password" value={slskPass} onChange={(e) => setSlskPass(e.target.value)} />
            <input type="number" placeholder="Listen Port (50300)" value={slskPort} onChange={(e) => setSlskPort(Number(e.target.value))} />
            <button type="submit">Save &amp; Restart Integrated Soulseek</button>
          </form>
        </section>
      )}

      {tab === 'preferences' && (
        <section style={{ background: '#0f172a', padding: '1.25rem', borderRadius: 10, border: '1px solid #1e293b' }}>
          <h2>4-Source Taste Sync (ListenBrainz, Last.fm, YouTube, Spotify)</h2>
          <p style={{ color: '#94a3b8' }}>Saved preference tracks: {pref?.total_saved_tracks ?? 0}</p>
          <form onSubmit={savePreferences} style={{ display: 'grid', gap: '0.75rem', maxWidth: 540, marginTop: '1rem' }}>
            <input placeholder="ListenBrainz Username" value={lbUser} onChange={(e) => setLbUser(e.target.value)} />
            <input placeholder="Last.fm Username" value={lfmUser} onChange={(e) => setLfmUser(e.target.value)} />
            <input type="password" placeholder="Last.fm API Key" value={lfmKey} onChange={(e) => setLfmKey(e.target.value)} />
            <textarea rows={3} placeholder="YouTube / YT Music Playlist URLs (one per line)" value={ytUrls} onChange={(e) => setYtUrls(e.target.value)} />
            <textarea rows={3} placeholder="Spotify Playlist URLs (one per line)" value={spUrls} onChange={(e) => setSpUrls(e.target.value)} />
            <label>
              <input type="checkbox" checked={autoDl} onChange={(e) => setAutoDl(e.target.checked)} /> Auto-queue missing tracks to Soulseek
            </label>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button type="submit">Save Sources</button>
              <button type="button" onClick={runPrefSync}>Sync All 4 Sources Now</button>
            </div>
          </form>
        </section>
      )}

      {tab === 'jellyfin' && (
        <section style={{ background: '#0f172a', padding: '1.25rem', borderRadius: 10, border: '1px solid #1e293b' }}>
          <h2>Jellyfin Auto-Formatted Paths</h2>
          <p style={{ color: '#94a3b8' }}>Root: {jfCfg?.library_root || './Transfer'} · Preset: {jfCfg?.preset || 'jellyfin_standard'}</p>
          {jfCfg?.examples && (
            <pre style={{ background: '#020617', padding: '0.75rem', borderRadius: 6, overflowX: 'auto' }}>
              {JSON.stringify(jfCfg.examples, null, 2)}
            </pre>
          )}
          <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.75rem' }}>
            <button type="button" onClick={previewJellyfinPaths}>Preview Compliance Scan</button>
            <button type="button" onClick={applyJellyfinPaths}>Format Library &amp; Scan Jellyfin</button>
          </div>
          {jfScan && (
            <pre style={{ background: '#020617', padding: '0.75rem', borderRadius: 6, marginTop: '0.75rem', overflowX: 'auto' }}>
              {JSON.stringify(jfScan, null, 2)}
            </pre>
          )}
        </section>
      )}

      {tab === 'symfonium' && (
        <section style={{ background: '#0f172a', padding: '1.25rem', borderRadius: 10, border: '1px solid #1e293b' }}>
          <h2>Symfonium &amp; Samsung Galaxy Watch Auto-Link</h2>
          <p style={{ color: '#94a3b8' }}>
            Jellyfin: {symf?.jellyfin_url} ({symf?.jellyfin_reachable ? 'Online' : 'Offline'}) · OpenSubsonic: {symf?.subsonic_url}
          </p>
          <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap', marginTop: '1rem' }}>
            {symf?.jellyfin_qr_svg && (
              <div>
                <div>Jellyfin QR</div>
                <div dangerouslySetInnerHTML={{ __html: symf.jellyfin_qr_svg }} />
              </div>
            )}
            {symf?.subsonic_qr_svg && (
              <div>
                <div>OpenSubsonic QR</div>
                <div dangerouslySetInnerHTML={{ __html: symf.subsonic_qr_svg }} />
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', marginTop: '1rem' }}>
            <button type="button" onClick={syncWatchPlaylist}>Build Samsung Watch Sync Playlist</button>
            <button type="button" onClick={startQuickConnect}>Jellyfin Quick Connect</button>
          </div>
          {qcCode && <p style={{ marginTop: '0.75rem' }}>Quick Connect Code: <strong>{qcCode}</strong></p>}
        </section>
      )}
    </div>
  );
}
