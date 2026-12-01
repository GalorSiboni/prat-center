import { t } from './i18n';
import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Button, ConfigProvider, Layout, Menu, Tooltip } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import heIL from 'antd/locale/he_IL';
import dayjs from 'dayjs';
import 'dayjs/locale/he';
import 'antd/dist/reset.css';
import { Admin } from './admin';
import { AccountAccess, type Role } from './accounts';
import { Simulator } from './simulator';
import { api, errorText } from './api';
import { Brand, logoUrl, type Branding } from './branding';
import './style.css';

dayjs.locale('he');
document.title = t('app.title');
document.querySelector('meta[name="description"]')?.setAttribute('content', t('app.description'));
const path = window.location.pathname.replace(/\/$/, '') || '/';
const simulator = path === '/simulator';
const pages = [
  { path: '/', label: t('dashboard.title') },
  { path: '/requests', label: t('requests.incoming') },
  { path: '/people', label: t('people.title') },
  { path: '/event-types', label: t('events.title') },
  { path: '/audit', label: t('audit.title') },
  { path: '/simulator', label: t('chat.navigation') },
];

function App() {
  const [role, setRole] = useState<Role | null>(null);
  const sidebarActions = useRef<HTMLDivElement>(null);
  const [branding, setBranding] = useState<Branding | null>(null);
  const [brandError, setBrandError] = useState('');
  function loadBranding() {
    setBrandError('');
    api<Branding>('/branding').then(setBranding).catch(error => setBrandError(errorText(error)));
  }
  useEffect(loadBranding, []);

  return <ConfigProvider direction="rtl" locale={heIL} theme={{ token: {
    colorPrimary: '#08746c',
    colorText: '#142b36',
    colorBgLayout: '#edf2f5',
    fontFamily: 'Arial, "Arial Hebrew", "Segoe UI", sans-serif',
    fontSize: 16,
    borderRadius: 8,
    controlHeight: 38,
  } }}>
    <Layout className="shell">
      <aside className="sidebar">
        <div className="brand"><Brand name={branding?.name} logo={logoUrl(branding)} /></div>
        <nav aria-label={t('app.navigation')}>
          <Menu mode="inline" selectedKeys={[path]} items={pages.filter(page =>
            (page.path !== '/audit' || role === 'admin') && (page.path !== '/simulator' || import.meta.env.DEV))
            .map(page => ({
            key: page.path, label: <a href={page.path}>{page.label}</a>,
          }))} />
        </nav>
        <div className="sidebar-actions">
          {role === 'admin' && <Tooltip title={t('app.settings')}>
            <Button href="/manage" type={path === '/manage' ? 'primary' : 'text'}
              icon={<SettingOutlined />} aria-label={t('app.settings')}
              aria-current={path === '/manage' ? 'page' : undefined} />
          </Tooltip>}
          <div ref={sidebarActions} />
        </div>
      </aside>
      <main className="workspace">{simulator && import.meta.env.DEV ? <Simulator /> :
        path === '/signup' || path === '/verify-email' ? <AccountAccess verify={path === '/verify-email'} /> : <Admin path={path} onRole={setRole} branding={branding} onBrandingUpdate={setBranding}
        sidebarActions={sidebarActions} brandError={brandError} reloadBranding={loadBranding} />}</main>
    </Layout>
  </ConfigProvider>;
}

createRoot(document.getElementById('root')!).render(<App />);
