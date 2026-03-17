import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useDropzone } from 'react-dropzone';
import api from './services/api';
import fortniteFightLogoBg from './assets/fortnite-fight-logo-bg.svg';
import './App.css';

/* ============================================================
   Helper: Dropzone Component
   ============================================================ */
function FileDropzone({ onDrop, accept, icon, text, hint, multiple = false }) {
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept,
    multiple,
  });

  return (
    <div {...getRootProps()} className={`dropzone ${isDragActive ? 'drag-active' : ''}`}>
      <input {...getInputProps()} />
      <div className="dropzone-icon">{icon}</div>
      <div className="dropzone-text">{text}</div>
      <div className="dropzone-hint">{hint}</div>
    </div>
  );
}

/* ============================================================
   Style Preview Component
   ============================================================ */
function StylePreview({ style }) {
  if (!style) return null;

  return (
    <div>
      <div className="style-preview">
        <div className="style-stat">
          <div className="style-stat-label">Cuts Per Minute</div>
          <div className="style-stat-value">{style.cuts_per_minute}</div>
          <div className="style-stat-bar">
            <div className="style-stat-bar-fill" style={{ width: `${Math.min(style.cuts_per_minute / 60 * 100, 100)}%` }} />
          </div>
        </div>

        <div className="style-stat">
          <div className="style-stat-label">Avg Clip Length</div>
          <div className="style-stat-value">{style.avg_clip_duration}s</div>
          <div className="style-stat-bar">
            <div className="style-stat-bar-fill" style={{ width: `${Math.min(style.avg_clip_duration / 5 * 100, 100)}%` }} />
          </div>
        </div>

        <div className="style-stat">
          <div className="style-stat-label">Beat Sync</div>
          <div className="style-stat-value">{Math.round(style.beat_sync_strength * 100)}%</div>
          <div className="style-stat-bar">
            <div className="style-stat-bar-fill" style={{ width: `${style.beat_sync_strength * 100}%` }} />
          </div>
        </div>

        <div className="style-stat">
          <div className="style-stat-label">Shake Intensity</div>
          <div className="style-stat-value">{Math.round(style.shake_intensity * 100)}%</div>
          <div className="style-stat-bar">
            <div className="style-stat-bar-fill" style={{ width: `${style.shake_intensity * 100}%` }} />
          </div>
        </div>

        <div className="style-stat">
          <div className="style-stat-label">Slow-Mo Factor</div>
          <div className="style-stat-value">{style.slow_mo_factor}x</div>
          <div className="style-stat-bar">
            <div className="style-stat-bar-fill" style={{ width: `${style.slow_mo_factor * 100}%` }} />
          </div>
        </div>

        <div className="style-stat">
          <div className="style-stat-label">Primary Transition</div>
          <div className="style-stat-value" style={{ fontSize: '1rem' }}>
            {style.primary_transition?.replace('_', ' ').toUpperCase()}
          </div>
        </div>
      </div>

      <div className="style-tags">
        <span className={`style-tag ${style.uses_speed_ramps ? 'active' : ''}`}>Speed Ramps</span>
        <span className={`style-tag ${style.uses_motion_blur ? 'active' : ''}`}>Motion Blur</span>
        <span className={`style-tag ${style.uses_vignette ? 'active' : ''}`}>Vignette</span>
        <span className={`style-tag ${style.uses_letterbox ? 'active' : ''}`}>Letterbox</span>
        <span className={`style-tag ${style.uses_rgb_split ? 'active' : ''}`}>RGB Split</span>
        <span className={`style-tag ${style.focus_on_kills ? 'active' : ''}`}>Focus on Kills</span>
        <span className={`style-tag ${style.skip_looting ? 'active' : ''}`}>Skip Looting</span>
        <span className={`style-tag ${style.include_building ? 'active' : ''}`}>Include Building</span>
      </div>
    </div>
  );
}

/* ============================================================
   Main App
   ============================================================ */
function App() {
  const logoBackgroundStyle = {
    backgroundImage: `linear-gradient(180deg, rgba(8, 8, 20, 0.1) 0%, rgba(8, 8, 20, 0.25) 100%), url('/fortnite-logo-custom.png'), url("${fortniteFightLogoBg}")`,
  };

  // Project state
  const [projectId, setProjectId] = useState(null);
  const [projectName, setProjectName] = useState('My Fortnite Edit');
  const [projectStatus, setProjectStatus] = useState('');
  const [progress, setProgress] = useState(0);
  const [progressMessage, setProgressMessage] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Account state
  const [currentUser, setCurrentUser] = useState(localStorage.getItem('fortnite_ai_user') || '');
  const [authMode, setAuthMode] = useState('login');
  const [authUsername, setAuthUsername] = useState('');
  const [authPassword, setAuthPassword] = useState('');
  const [authLoading, setAuthLoading] = useState(false);
  const [accountProjects, setAccountProjects] = useState([]);

  // Files
  const [styleVideos, setStyleVideos] = useState([]);
  const [rawFootageFiles, setRawFootageFiles] = useState([]);
  const [musicFile, setMusicFile] = useState(null);
  const [customInstructions, setCustomInstructions] = useState('');

  // URL inputs
  const [styleUrl, setStyleUrl] = useState('');
  const [styleUrlLoading, setStyleUrlLoading] = useState(false);
  const [rawUrl, setRawUrl] = useState('');
  const [rawUrlLoading, setRawUrlLoading] = useState(false);

  // Style
  const [learnedStyle, setLearnedStyle] = useState(null);

  // Output
  const [outputReady, setOutputReady] = useState(false);

  // Backend status
  const [backendConnected, setBackendConnected] = useState(false);

  // WebSocket ref
  const wsRef = useRef(null);

  const resetProjectState = useCallback(() => {
    setProjectId(null);
    setStyleVideos([]);
    setRawFootageFiles([]);
    setMusicFile(null);
    setLearnedStyle(null);
    setOutputReady(false);
    setProgress(0);
    setProgressMessage('');
    setProjectStatus('');
    setErrorMsg('');
    setCustomInstructions('');
  }, []);

  const hydrateProjectState = useCallback((data = {}, nameOverride = null, idOverride = null) => {
    if (idOverride) setProjectId(idOverride);
    setProjectName(nameOverride || data.name || 'My Fortnite Edit');
    setProjectStatus(data.status || 'created');
    setProgress(data.progress || 0);
    setProgressMessage(data.progress_message || '');
    setOutputReady(Boolean(data.output_path));
    setLearnedStyle(data.style || null);
    setCustomInstructions(data.custom_instructions || '');
    setMusicFile(data.has_music ? { name: 'Uploaded music track' } : null);

    const rawCount = Number(data.raw_footage_count || 0);
    setRawFootageFiles(
      rawCount > 0
        ? Array.from({ length: rawCount }, (_, i) => ({
            name: `Gameplay clip ${i + 1}`,
            info: null,
          }))
        : []
    );

    const styleCount = Number(data.style_videos || 0);
    setStyleVideos(
      styleCount > 0
        ? Array.from({ length: styleCount }, (_, i) => ({
            name: `Style video ${i + 1}`,
            info: null,
          }))
        : []
    );
  }, []);

  const refreshAccountProjects = useCallback(async () => {
    if (!currentUser) {
      setAccountProjects([]);
      return;
    }
    try {
      const data = await api.myProjects();
      setAccountProjects(data.projects || []);
    } catch (err) {
      setAccountProjects([]);
      const msg = (err?.message || '').toLowerCase();
      if (msg.includes('session expired') || msg.includes('please log in')) {
        api.clearAuth();
        setCurrentUser('');
        resetProjectState();
        setErrorMsg('Your session expired. Please sign in again.');
      }
    }
  }, [currentUser, resetProjectState]);

  // Check backend health
  useEffect(() => {
    const check = async () => {
      try {
        const res = await api.health();
        setBackendConnected(res.status === 'ok');
      } catch {
        setBackendConnected(false);
      }
    };
    check();
    const interval = setInterval(check, 10000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    refreshAccountProjects();
  }, [refreshAccountProjects]);

  const handleSignup = useCallback(async () => {
    if (!authUsername.trim() || !authPassword.trim()) {
      setErrorMsg('Enter username and password');
      return;
    }
    setAuthLoading(true);
    setErrorMsg('');
    try {
      const res = await api.signup(authUsername.trim(), authPassword);
      setCurrentUser(res.username);
      setAuthPassword('');
      setAuthUsername('');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to create account');
    } finally {
      setAuthLoading(false);
    }
  }, [authUsername, authPassword]);

  const handleLogin = useCallback(async () => {
    if (!authUsername.trim() || !authPassword.trim()) {
      setErrorMsg('Enter username and password');
      return;
    }
    setAuthLoading(true);
    setErrorMsg('');
    try {
      const res = await api.login(authUsername.trim(), authPassword);
      setCurrentUser(res.username);
      setAuthPassword('');
      setAuthUsername('');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to login');
    } finally {
      setAuthLoading(false);
    }
  }, [authUsername, authPassword]);

  const handleLogout = useCallback(() => {
    api.clearAuth();
    setCurrentUser('');
    setAccountProjects([]);
    resetProjectState();
  }, [resetProjectState]);

  useEffect(() => {
    const handleAuthExpired = (event) => {
      api.clearAuth();
      setCurrentUser('');
      setAccountProjects([]);
      resetProjectState();
      setErrorMsg(event?.detail || 'Your session expired. Please sign in again.');
    };

    window.addEventListener('fortnite-auth-expired', handleAuthExpired);
    return () => window.removeEventListener('fortnite-auth-expired', handleAuthExpired);
  }, [resetProjectState]);

  const handleOpenExistingProject = useCallback(async (existingProjectId, existingProjectName) => {
    setErrorMsg('');
    try {
      const data = await api.getProject(existingProjectId);
      hydrateProjectState(data, existingProjectName, existingProjectId);
    } catch (err) {
      setErrorMsg(err.message || 'Could not open this old project');
    }
  }, [hydrateProjectState]);

  const handleDownloadOutput = useCallback(async () => {
    if (!projectId) return;
    setErrorMsg('');
    try {
      const { blob, filename } = await api.downloadProject(projectId);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename || `${projectName || 'fortnite_edit'}_edited.mp4`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setErrorMsg(err.message || 'Download failed');
    }
  }, [projectId, projectName]);

  // Connect WebSocket when project exists
  useEffect(() => {
    if (!projectId) return;

    const ws = api.connectProgress(projectId, (data) => {
      setProjectStatus(data.status);
      setProgress(data.progress);
      setProgressMessage(data.message);
      if (data.error) setErrorMsg(data.error);
      if (data.output_ready) setOutputReady(true);
    });
    wsRef.current = ws;

    return () => {
      if (ws.readyState <= 1) ws.close();
    };
  }, [projectId]);

  // Poll project for style info
  useEffect(() => {
    if (!projectId) return;
    const poll = setInterval(async () => {
      try {
        const data = await api.getProject(projectId);
        setProjectStatus(data.status);
        setProgress(data.progress);
        setProgressMessage(data.progress_message);
        if (data.error_message) {
          setErrorMsg(data.error_message);
        } else {
          setErrorMsg('');
        }
        if (data.style) setLearnedStyle(data.style);
        setCustomInstructions(data.custom_instructions || '');
        setMusicFile(data.has_music ? { name: 'Uploaded music track' } : null);

        const rawCount = Number(data.raw_footage_count || 0);
        if (rawCount !== rawFootageFiles.length) {
          setRawFootageFiles(
            rawCount > 0
              ? Array.from({ length: rawCount }, (_, i) => ({
                  name: `Gameplay clip ${i + 1}`,
                  info: null,
                }))
              : []
          );
        }

        const styleCount = Number(data.style_videos || 0);
        if (styleCount !== styleVideos.length) {
          setStyleVideos(
            styleCount > 0
              ? Array.from({ length: styleCount }, (_, i) => ({
                  name: `Style video ${i + 1}`,
                  info: null,
                }))
              : []
          );
        }

        setOutputReady(Boolean(data.output_path));
      } catch (err) {
        const msg = (err?.message || '').toLowerCase();
        if (msg.includes('project not found') || msg.includes('404')) {
          setErrorMsg('Project session expired after backend restart. Please start a new project.');
          resetProjectState();
        }
      }
    }, 2000);
    return () => clearInterval(poll);
  }, [projectId, rawFootageFiles.length, resetProjectState, styleVideos.length]);

  // ---- Create project ----
  const handleCreateProject = useCallback(async () => {
    if (!currentUser) {
      setErrorMsg('Please log in first');
      return;
    }
    try {
      setErrorMsg('');
      setStyleVideos([]);
      setRawFootageFiles([]);
      setMusicFile(null);
      setLearnedStyle(null);
      setOutputReady(false);
      setProgress(0);
      setProgressMessage('');
      setProjectStatus('');
      setCustomInstructions('');
      const res = await api.createProject(projectName);
      setProjectId(res.project_id);
      setProjectStatus(res.status);
      refreshAccountProjects();
    } catch (err) {
      setErrorMsg(err.message || 'Failed to create project. Is the backend running?');
    }
  }, [currentUser, projectName, refreshAccountProjects]);

  // ---- Upload style videos ----
  const handleStyleDrop = useCallback(async (files) => {
    if (!projectId) return;
    setErrorMsg('');
    for (const file of files) {
      if (styleVideos.length >= 5) break;
      try {
        const res = await api.uploadStyleVideo(projectId, file);
        setStyleVideos(prev => [...prev, {
          name: file.name,
          info: res.video_info,
        }]);
      } catch (err) {
        setErrorMsg(err.message || `Failed to upload ${file.name}`);
      }
    }
  }, [projectId, styleVideos]);

  // ---- Import style video from URL ----
  const handleStyleUrl = useCallback(async () => {
    if (!projectId || !styleUrl.trim()) return;
    setErrorMsg('');
    setStyleUrlLoading(true);
    try {
      const res = await api.importStyleVideoUrl(projectId, styleUrl.trim());
      const urlName = styleUrl.split('/').pop().split('?')[0] || 'Linked video';
      setStyleVideos(prev => [...prev, { name: `🔗 ${urlName}`, info: res.video_info }]);
      setStyleUrl('');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to import video from URL');
    } finally {
      setStyleUrlLoading(false);
    }
  }, [projectId, styleUrl]);

  // ---- Upload raw footage ----
  const handleRawDrop = useCallback(async (files) => {
    if (!projectId || !files.length) return;
    setErrorMsg('');
    for (const file of files) {
      try {
        const res = await api.uploadRawFootage(projectId, file);
        setRawFootageFiles(prev => [...prev, {
          name: file.name,
          info: res.video_info,
        }]);
      } catch (err) {
        setErrorMsg(err.message || `Failed to upload ${file.name}`);
      }
    }
  }, [projectId]);

  // ---- Import raw footage from URL ----
  const handleRawUrl = useCallback(async () => {
    if (!projectId || !rawUrl.trim()) return;
    setErrorMsg('');
    setRawUrlLoading(true);
    try {
      const res = await api.importRawFootageUrl(projectId, rawUrl.trim());
      const urlName = rawUrl.split('/').pop().split('?')[0] || 'Linked video';
      setRawFootageFiles(prev => [...prev, { name: `🔗 ${urlName}`, info: res.video_info }]);
      setRawUrl('');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to import video from URL');
    } finally {
      setRawUrlLoading(false);
    }
  }, [projectId, rawUrl]);

  // ---- Upload music ----
  const handleMusicDrop = useCallback(async (files) => {
    if (!projectId || !files.length) return;
    setErrorMsg('');
    try {
      await api.uploadMusic(projectId, files[0]);
      setMusicFile({ name: files[0].name });
    } catch (err) {
      setErrorMsg(err.message || 'Failed to upload music');
    }
  }, [projectId]);

  // ---- Analyze style ----
  const handleAnalyzeStyle = useCallback(async () => {
    if (!projectId) return;
    setErrorMsg('');
    try {
      await api.analyzeStyle(projectId);
      setProjectStatus('analyzing_style');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to start style analysis');
    }
  }, [projectId]);

  // ---- Generate edit ----
  const handleGenerate = useCallback(async () => {
    if (!projectId) return;
    setErrorMsg('');
    setOutputReady(false);
    try {
      await api.generateEdit(projectId, null, customInstructions || null);
      setProjectStatus('editing');
    } catch (err) {
      setErrorMsg(err.message || 'Failed to start editing');
    }
  }, [projectId, customInstructions]);

  // ---- Derived state ----
  const isAnalyzing = projectStatus === 'analyzing_style';
  const isEditing = projectStatus === 'editing';
  const styleReady = projectStatus === 'style_ready' || learnedStyle !== null;
  const isWorking = isAnalyzing || isEditing;

  // ================================================================
  //  RENDER
  // ================================================================

  // Landing screens (auth + project lobby)
  if (!projectId) {
    return (
      <div>
        <header className="app-header">
          <div className="app-logo">
            <div className="app-logo-icon fortnite-ai-logo" aria-label="Fortnite AI logo" style={logoBackgroundStyle}>
              <span className="ai-front-icon" aria-hidden="true">🤖</span>
            </div>
            <div>
              <h1>FortniteAI Editor</h1>
              <span>AI-Powered Video Editing</span>
            </div>
          </div>
          <div className={`header-status ${backendConnected ? 'status-connected' : 'status-disconnected'}`}>
            <span className="status-dot" />
            {backendConnected ? 'Backend Connected' : 'Backend Offline'}
          </div>
        </header>

        <main className="app-main">
          <div className="welcome" style={{ maxWidth: 760 }}>
            {errorMsg && (
              <div className="error-message" style={{ maxWidth: 620, margin: '0 auto 1rem' }}>
                ⚠️ {errorMsg}
              </div>
            )}

            {!currentUser ? (
              <>
                <div className="welcome-icon">🔐</div>
                <h2>{authMode === 'login' ? 'Log In to Continue' : 'Create Your Account'}</h2>
                <p>
                  To use AI video editing, choose one option below: <strong>Log In</strong> or <strong>Create Account</strong>.
                </p>

                <div className="btn-group" style={{ justifyContent: 'center', marginBottom: '1rem' }}>
                  <button
                    className={`btn ${authMode === 'login' ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => setAuthMode('login')}
                    disabled={authLoading}
                  >
                    Sign In
                  </button>
                  <button
                    className={`btn ${authMode === 'signup' ? 'btn-primary' : 'btn-secondary'}`}
                    onClick={() => setAuthMode('signup')}
                    disabled={authLoading}
                  >
                    Create Account
                  </button>
                </div>

                <input
                  type="text"
                  className="project-name-input"
                  value={authUsername}
                  onChange={(e) => setAuthUsername(e.target.value)}
                  placeholder="Username"
                  disabled={authLoading}
                />

                <input
                  type="password"
                  className="project-name-input"
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  placeholder="Password"
                  disabled={authLoading}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      if (authMode === 'login') handleLogin();
                      else handleSignup();
                    }
                  }}
                />

                <div className="btn-group" style={{ justifyContent: 'center' }}>
                  <button
                    className="btn btn-primary btn-large"
                    onClick={authMode === 'login' ? handleLogin : handleSignup}
                    disabled={!backendConnected || authLoading}
                  >
                    {authLoading ? '⏳ Please wait…' : authMode === 'login' ? '🔓 Sign In' : '🆕 Create Account'}
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="welcome-icon">👋</div>
                <h2>Welcome back, {currentUser}</h2>
                <p>Create a new project or open one of your older projects.</p>

                <input
                  type="text"
                  className="project-name-input"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder="Project name..."
                />

                <div className="btn-group" style={{ justifyContent: 'center' }}>
                  <button
                    className="btn btn-primary btn-large"
                    onClick={handleCreateProject}
                    disabled={!backendConnected}
                  >
                    🚀 Start New Project
                  </button>
                  <button className="btn btn-secondary btn-large" onClick={handleLogout}>
                    🚪 Log Out
                  </button>
                </div>

                <div className="step-card" style={{ marginTop: '1.5rem', textAlign: 'left' }}>
                  <div className="step-header">
                    <div className="step-number">📁</div>
                    <div>
                      <div className="step-title">Your Old Projects</div>
                      <div className="step-subtitle">Open a previous project from your account</div>
                    </div>
                  </div>

                  {accountProjects.length === 0 ? (
                    <div style={{ color: 'var(--text-muted)' }}>No old projects yet.</div>
                  ) : (
                    <div className="uploaded-files">
                      {accountProjects.slice(0, 20).map((p) => (
                        <div key={p.project_id} className="uploaded-file" style={{ gap: '0.75rem' }}>
                          <div className="uploaded-file-thumb">🎬</div>
                          <div className="uploaded-file-name" style={{ flex: 1 }}>
                            {p.name} <span style={{ color: 'var(--text-muted)' }}>• {p.status}</span>
                          </div>
                          <button
                            className="btn btn-secondary"
                            onClick={() => handleOpenExistingProject(p.project_id, p.name)}
                          >
                            Open
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}

            {!backendConnected && (
              <div className="error-message" style={{ maxWidth: 500, margin: '1.5rem auto 0' }}>
                Backend is not running. Start it with: <code>cd backend && python run.py</code>
              </div>
            )}
          </div>
        </main>
      </div>
    );
  }

  // Main workflow
  return (
    <div>
      <header className="app-header">
        <div className="app-logo">
          <div className="app-logo-icon fortnite-ai-logo" aria-label="Fortnite AI logo" style={logoBackgroundStyle}>
            <span className="ai-front-icon" aria-hidden="true">🤖</span>
          </div>
          <div>
            <h1>FortniteAI Editor</h1>
            <span>{projectName}</span>
          </div>
        </div>
        <div className={`header-status ${backendConnected ? 'status-connected' : 'status-disconnected'}`}>
          <span className="status-dot" />
          {backendConnected ? 'Connected' : 'Offline'}
        </div>
      </header>

      <main className="app-main">
        {errorMsg && <div className="error-message">⚠️ {errorMsg}</div>}

        <div className="workflow">

          {/* ---- Step 1: Upload Style Videos ---- */}
          <div className={`step-card ${!styleReady ? 'active' : 'completed'}`}>
            <div className="step-header">
              <div className="step-number">{styleVideos.length >= 3 && !isAnalyzing && !styleReady ? '1' : styleReady ? '✓' : '1'}</div>
              <div>
                <div className="step-title">Upload Your Edited Videos</div>
                <div className="step-subtitle">
                  Drop 3-5 videos you've already edited in your style ({styleVideos.length}/5 uploaded)
                </div>
              </div>
            </div>

            {styleVideos.length < 5 && !styleReady && (
              <div>
                <FileDropzone
                  onDrop={handleStyleDrop}
                  accept={{ 'video/*': ['.mp4', '.mov', '.avi', '.mkv', '.webm'] }}
                  multiple={true}
                  icon="🎬"
                  text="Drop your edited videos here"
                  hint="MP4, MOV, AVI, MKV • Max 5 videos"
                />

                <div className="url-divider"><span>or paste a link</span></div>

                <div className="url-input-row">
                  <input
                    type="text"
                    className="url-input"
                    placeholder="https://example.com/my-edit.mp4"
                    value={styleUrl}
                    onChange={(e) => setStyleUrl(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleStyleUrl()}
                    disabled={styleUrlLoading}
                  />
                  <button
                    className="btn btn-secondary"
                    onClick={handleStyleUrl}
                    disabled={!styleUrl.trim() || styleUrlLoading}
                  >
                    {styleUrlLoading ? '⏳ Downloading…' : '🔗 Import'}
                  </button>
                </div>
              </div>
            )}

            {styleVideos.length > 0 && (
              <div className="uploaded-files">
                {styleVideos.map((v, i) => (
                  <div key={i} className="uploaded-file">
                    <div className="uploaded-file-thumb">🎥</div>
                    <div className="uploaded-file-name">{v.name}</div>
                    <div className="uploaded-file-check">✓</div>
                  </div>
                ))}
              </div>
            )}

            {styleVideos.length >= 3 && !styleReady && !isAnalyzing && (
              <div className="btn-group">
                <button className="btn btn-primary" onClick={handleAnalyzeStyle}>
                  🧠 Analyze My Style
                </button>
              </div>
            )}

            {isAnalyzing && (
              <div className="progress-section">
                <div className="progress-bar-outer">
                  <div className="progress-bar-inner" style={{ width: `${progress}%` }} />
                </div>
                <div className="progress-text">
                  <span className="progress-message">{progressMessage || 'Analyzing...'}</span>
                  <span className="progress-percent">{Math.round(progress)}%</span>
                </div>
              </div>
            )}

            {styleReady && learnedStyle && (
              <div>
                <div style={{ color: 'var(--success)', fontWeight: 700, marginBottom: '1rem', fontSize: '0.95rem' }}>
                  ✅ Style learned successfully!
                </div>
                <StylePreview style={learnedStyle} />
              </div>
            )}
          </div>

          {/* ---- Step 2: Upload Raw Footage ---- */}
          <div className={`step-card ${styleReady && rawFootageFiles.length === 0 ? 'active' : rawFootageFiles.length > 0 ? 'completed' : ''}`}>
            <div className="step-header">
              <div className="step-number">{rawFootageFiles.length > 0 ? '✓' : '2'}</div>
              <div>
                <div className="step-title">Upload Raw Fortnite Gameplay</div>
                <div className="step-subtitle">
                  Your unedited Fortnite footage that the AI will edit ({rawFootageFiles.length} uploaded)
                </div>
              </div>
            </div>

            {styleReady && (
              <div>
                <FileDropzone
                  onDrop={handleRawDrop}
                  accept={{ 'video/*': ['.mp4', '.mov', '.avi', '.mkv', '.webm'] }}
                  multiple={true}
                  icon="🎮"
                  text="Drop your raw Fortnite gameplay clips"
                  hint="Drop one or more clips • The AI will combine and edit them in your style"
                />

                <div className="url-divider"><span>or paste a link</span></div>

                <div className="url-input-row">
                  <input
                    type="text"
                    className="url-input"
                    placeholder="https://example.com/gameplay.mp4"
                    value={rawUrl}
                    onChange={(e) => setRawUrl(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleRawUrl()}
                    disabled={rawUrlLoading}
                  />
                  <button
                    className="btn btn-secondary"
                    onClick={handleRawUrl}
                    disabled={!rawUrl.trim() || rawUrlLoading}
                  >
                    {rawUrlLoading ? '⏳ Downloading…' : '🔗 Import'}
                  </button>
                </div>
              </div>
            )}

            {rawFootageFiles.length > 0 && (
              <div className="uploaded-files">
                {rawFootageFiles.map((clip, i) => (
                  <div key={i} className="uploaded-file">
                    <div className="uploaded-file-thumb">🎮</div>
                    <div className="uploaded-file-name">{clip.name}</div>
                    <div className="uploaded-file-check">✓</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* ---- Step 3: Music (Optional) ---- */}
          <div className={`step-card ${rawFootageFiles.length > 0 && !musicFile && !isEditing ? 'active' : musicFile ? 'completed' : ''}`}>
            <div className="step-header">
              <div className="step-number">{musicFile ? '✓' : '3'}</div>
              <div>
                <div className="step-title">Add Music <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span></div>
                <div className="step-subtitle">
                  Add a song and the AI will sync cuts to the beat
                </div>
              </div>
            </div>

            {rawFootageFiles.length > 0 && !musicFile && !isEditing && !outputReady && (
              <div>
                <FileDropzone
                  onDrop={handleMusicDrop}
                  accept={{ 'audio/*': ['.mp3', '.wav', '.ogg', '.m4a', '.flac'] }}
                  icon="🎵"
                  text="Drop a music track (optional)"
                  hint="MP3, WAV, OGG • Cuts will sync to the beat"
                />
                
                {/* Custom Instructions */}
                <div style={{ marginTop: '1.5rem', marginBottom: '1rem' }}>
                  <label htmlFor="custom-instructions" style={{ 
                    display: 'block', 
                    marginBottom: '0.5rem',
                    fontSize: '0.95rem',
                    color: 'var(--text-primary)',
                    fontWeight: 500
                  }}>
                    ✏️ Custom Instructions (Optional)
                  </label>
                  <textarea
                    id="custom-instructions"
                    value={customInstructions}
                    onChange={(e) => setCustomInstructions(e.target.value)}
                    placeholder="e.g., Make it fast-paced, focus on building clips, add more transitions..."
                    style={{
                      width: '100%',
                      minHeight: '80px',
                      padding: '0.75rem',
                      fontSize: '0.95rem',
                      borderRadius: '8px',
                      border: '1px solid var(--border)',
                      backgroundColor: 'var(--bg-secondary)',
                      color: 'var(--text-primary)',
                      fontFamily: 'inherit',
                      resize: 'vertical',
                      outline: 'none',
                    }}
                    onFocus={(e) => e.target.style.borderColor = 'var(--primary)'}
                    onBlur={(e) => e.target.style.borderColor = 'var(--border)'}
                  />
                  <div style={{ 
                    fontSize: '0.85rem', 
                    color: 'var(--text-muted)', 
                    marginTop: '0.5rem' 
                  }}>
                    Tell the AI how you want your video edited
                  </div>
                </div>

                <div className="btn-group">
                  <button className="btn btn-primary btn-large" onClick={handleGenerate} disabled={isEditing}>
                    ⚡ Generate Edit (No Music)
                  </button>
                </div>
              </div>
            )}

            {musicFile && (
              <div className="uploaded-files">
                <div className="uploaded-file">
                  <div className="uploaded-file-thumb">🎵</div>
                  <div className="uploaded-file-name">{musicFile.name}</div>
                  <div className="uploaded-file-check">✓</div>
                </div>
              </div>
            )}

            {musicFile && !isEditing && !outputReady && (
              <div>
                {/* Custom Instructions */}
                <div style={{ marginTop: '1.5rem', marginBottom: '1rem' }}>
                  <label htmlFor="custom-instructions-music" style={{ 
                    display: 'block', 
                    marginBottom: '0.5rem',
                    fontSize: '0.95rem',
                    color: 'var(--text-primary)',
                    fontWeight: 500
                  }}>
                    ✏️ Custom Instructions (Optional)
                  </label>
                  <textarea
                    id="custom-instructions-music"
                    value={customInstructions}
                    onChange={(e) => setCustomInstructions(e.target.value)}
                    placeholder="e.g., Make it fast-paced, focus on building clips, add more transitions..."
                    style={{
                      width: '100%',
                      minHeight: '80px',
                      padding: '0.75rem',
                      fontSize: '0.95rem',
                      borderRadius: '8px',
                      border: '1px solid var(--border)',
                      backgroundColor: 'var(--bg-secondary)',
                      color: 'var(--text-primary)',
                      fontFamily: 'inherit',
                      resize: 'vertical',
                      outline: 'none',
                    }}
                    onFocus={(e) => e.target.style.borderColor = 'var(--primary)'}
                    onBlur={(e) => e.target.style.borderColor = 'var(--border)'}
                  />
                  <div style={{ 
                    fontSize: '0.85rem', 
                    color: 'var(--text-muted)', 
                    marginTop: '0.5rem' 
                  }}>
                    Tell the AI how you want your video edited
                  </div>
                </div>

                <div className="btn-group">
                  <button className="btn btn-primary btn-large" onClick={handleGenerate}>
                    ⚡ Generate Beat-Synced Edit
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* ---- Step 4: Generation Progress ---- */}
          {(isEditing || outputReady) && (
            <div className={`step-card ${isEditing ? 'active' : 'completed'}`}>
              <div className="step-header">
                <div className="step-number">{outputReady ? '✓' : '4'}</div>
                <div>
                  <div className="step-title">{outputReady ? 'Edit Complete!' : 'AI Is Editing...'}</div>
                  <div className="step-subtitle">
                    {outputReady
                      ? 'Your video is ready to download'
                      : 'Detecting moments, applying effects, rendering...'}
                  </div>
                </div>
              </div>

              {isEditing && (
                <div className="progress-section">
                  <div className="progress-bar-outer">
                    <div className="progress-bar-inner" style={{ width: `${progress}%` }} />
                  </div>
                  <div className="progress-text">
                    <span className="progress-message">{progressMessage || 'Working...'}</span>
                    <span className="progress-percent">{Math.round(progress)}%</span>
                  </div>
                </div>
              )}

              {outputReady && (
                <div className="result-section">
                  <h3>🎉 Your Video Is Ready!</h3>
                  <p>The AI edited your Fortnite gameplay in your signature style.</p>
                  <div className="btn-group" style={{ justifyContent: 'center' }}>
                    <button
                      className="btn btn-primary btn-large"
                      onClick={handleGenerate}
                    >
                      ⚡ Edit Again
                    </button>
                    <button
                      className="btn btn-success btn-large"
                      onClick={handleDownloadOutput}
                    >
                      📥 Download Edited Video
                    </button>
                    <button className="btn btn-secondary btn-large" onClick={() => {
                      resetProjectState();
                      refreshAccountProjects();
                    }}>
                      🔄 New Project
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
