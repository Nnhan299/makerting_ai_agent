import React, { useState } from 'react';
import {
  Sparkles,
  User,
  Lock,
  Eye,
  EyeOff,
  LogIn,
  AlertCircle,
} from 'lucide-react';
import '../auth.css';
import { loginApi } from '../api';

export default function Login({ onLoginSuccess }) {
  const [showPassword, setShowPassword] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const handleLogin = async (e) => {
    if (e) e.preventDefault();
    if (!username.trim() || !password) {
      setErrorMsg('Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.');
      return;
    }
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await loginApi(username.trim(), password, rememberMe);
      if (res && res.user && res.token) {
        localStorage.setItem('aura_token', res.token);
        if (rememberMe) {
          localStorage.setItem('aura_active_user', JSON.stringify(res.user));
        }
        if (onLoginSuccess) {
          onLoginSuccess(res.user);
        }
      } else {
        throw new Error('Dữ liệu xác thực JWT không hợp lệ từ máy chủ.');
      }
    } catch (err) {
      console.error('Login error:', err);
      setErrorMsg(err.message || 'Tên đăng nhập hoặc mật khẩu không chính xác.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-wrapper">
      <main className="auth-viewport">
        <div className="auth-card">
          {/* LEFT PANEL: UNIFIED 3D CRYSTAL-GLASS SPARKLES EMBLEM + AURAAI WORDMARK */}
          <section className="brand-panel brand-panel--showcase" aria-label="AuraAI">
            <div className="brand-showcase-stack">
              <div className="brand-emblem-stage">
                <img
                  src="/login-3d-art.jpg"
                  alt="AuraAI"
                  className="brand-emblem-3d"
                  draggable="false"
                />
              </div>
            </div>
          </section>

          {/* RIGHT PANEL: LOGIN FORM */}
          <section className="form-panel" aria-label="Biểu mẫu đăng nhập">
            <div className="form-brand-top">
              <div className="logo-group">
                <div className="logo-mark" aria-hidden="true">
                  <Sparkles size={23} strokeWidth={2.2} />
                </div>
                <div>
                  <div className="logo-name">AuraAI</div>
                  <span className="logo-sub mono-text">MARKETING STUDIO</span>
                </div>
              </div>
            </div>

            <div className="form-container">
              <header className="form-header">
                <div className="form-title-row">
                  <h2 className="form-title">Đăng nhập AuraAI</h2>
                </div>
              </header>

              {errorMsg && (
                <div className="auth-error" role="alert">
                  <AlertCircle size={16} strokeWidth={2} style={{ flexShrink: 0 }} />
                  <span>{errorMsg}</span>
                </div>
              )}

              <form id="loginForm" className="auth-form" onSubmit={handleLogin} noValidate>
                <div className="field-group">
                  <label htmlFor="workEmail" className="field-label">
                    Tên đăng nhập <span className="req">*</span>
                  </label>
                  <div className="input-box">
                    <span className="input-icon" aria-hidden="true">
                      <User size={16} strokeWidth={1.9} />
                    </span>
                    <input
                      type="text"
                      id="workEmail"
                      name="email"
                      className="field-input"
                      placeholder="Nhập tên đăng nhập"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      required
                      autoComplete="username"
                    />
                  </div>
                </div>

                <div className="field-group">
                  <div className="label-row">
                    <label htmlFor="workPassword" className="field-label">
                      Mật khẩu <span className="req">*</span>
                    </label>
                    <a
                      href="#forgot-password"
                      onClick={(e) => {
                        e.preventDefault();
                        alert('Vui lòng liên hệ Quản trị viên (Admin) hệ thống để đặt lại mật khẩu.');
                      }}
                      className="forgot-link"
                    >
                      Quên mật khẩu?
                    </a>
                  </div>
                  <div className="input-box">
                    <span className="input-icon" aria-hidden="true">
                      <Lock size={16} strokeWidth={1.9} />
                    </span>
                    <input
                      type={showPassword ? 'text' : 'password'}
                      id="workPassword"
                      name="password"
                      className="field-input"
                      placeholder="Nhập mật khẩu tài khoản"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                      autoComplete="current-password"
                    />
                    <button
                      type="button"
                      id="togglePwdBtn"
                      className="pwd-toggle"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label="Hiện hoặc ẩn mật khẩu"
                    >
                      {showPassword ? (
                        <EyeOff size={16} strokeWidth={1.9} />
                      ) : (
                        <Eye id="eyeIcon" size={16} strokeWidth={1.9} />
                      )}
                    </button>
                  </div>
                </div>

                <div className="options-row">
                  <label className="checkbox-label">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                    />
                    <span>Ghi nhớ đăng nhập (30 ngày)</span>
                  </label>
                </div>

                <button type="submit" className="btn-submit" id="submitBtn" disabled={loading}>
                  <LogIn size={17} strokeWidth={2.2} />
                  <span>{loading ? 'Đang xác thực phiên làm việc...' : 'Đăng nhập với AuraAI'}</span>
                </button>
              </form>
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
