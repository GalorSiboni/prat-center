import { t } from './i18n';
import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Button, ConfigProvider, Drawer, Layout, Menu, Tooltip } from 'antd';
import { MenuOutlined, SettingOutlined } from '@ant-design/icons';
import heIL from 'antd/locale/he_IL';
import dayjs from 'dayjs';
import 'dayjs/locale/he';
import 'antd/dist/reset.css';
import { Admin } from './admin';
import { AccountAccess, type Role } from './accounts';
import { Simulator } from './simulator';
import { api, errorText } from './api';
import { Brand, backgroundUrl, logoUrl, type Branding } from './branding';
import './style.css';

dayjs.locale('he');
document.title = t('app.title');
document.querySelector('meta[name="description"]')?.setAttribute('content', t('app.description'));
const path = window.location.pathname.replace(/\/$/, '') || '/';
const guestChat = path === '/chat';
const simulator = path === '/simulator' && import.meta.env.DEV;
const accountPage = path === '/signup';
const narrowScreen = window.matchMedia('(max-width: 760px)');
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
  const [sidebarActions, setSidebarActions] = useState<HTMLDivElement | null>(null);
  const [mobile, setMobile] = useState(narrowScreen.matches);
  const [menuOpen, setMenuOpen] = useState(false);
  const [branding, setBranding] = useState<Branding | null>(null);
  const [brandError, setBrandError] = useState('');
  function loadBranding() {
    setBrandError('');
    api<Branding>('/branding').then(setBranding).catch(error => setBrandError(errorText(error)));
  }
  useEffect(loadBranding, []);

  useEffect(() => {
    function updateViewport(event: MediaQueryListEvent) {
      setMobile(event.matches);
      if (!event.matches) setMenuOpen(false);
    }
    narrowScreen.addEventListener('change', updateViewport);
    return () => narrowScreen.removeEventListener('change', updateViewport);
  }, []);
  function updateRole(value: Role | null) {
    setRole(value);
    if (!value) setMenuOpen(false);
  }
  const background = backgroundUrl(branding);
  const brand = <Brand name={branding?.name} logo={logoUrl(branding)} />;
  const desktopSidebar = role !== null && !mobile;
  const navigation = role && <>
    <nav aria-label={t('app.navigation')}>
      <Menu mode="inline" selectedKeys={[path]} items={pages.filter(page =>
        (page.path !== '/audit' || role === 'admin') && (page.path !== '/simulator' || import.meta.env.DEV))
        .map(page => ({ key: page.path, label: <a href={page.path}>{page.label}</a> }))} />
    </nav>
    <div className="sidebar-actions">
      {role === 'admin' && <Tooltip title={t('app.settings')}>
        <Button href="/manage" type={path === '/manage' ? 'primary' : 'text'}
          icon={<SettingOutlined />} aria-label={t('app.settings')}
          aria-current={path === '/manage' ? 'page' : undefined} />
      </Tooltip>}
      <div ref={setSidebarActions} />
    </div>
  </>;
  return <ConfigProvider direction="rtl" locale={heIL} theme={{ token: {
    colorPrimary: '#08746c',
    colorText: '#142b36',
    colorBgLayout: '#edf2f5',
    fontFamily: 'Arial, "Arial Hebrew", "Segoe UI", sans-serif',
    fontSize: 16,
    borderRadius: 8,
    controlHeight: 38,
  } }}>
    <Layout className={desktopSidebar ? 'shell shell-sidebar' : 'shell shell-header'}>
      {desktopSidebar ? <aside className="sidebar">
        <div className="brand">{brand}</div>
        {navigation}
      </aside> : <header className="workspace-header">
        {role && <Button type="text" icon={<MenuOutlined />} aria-label={t('app.open_menu')}
          aria-expanded={menuOpen} className="mobile-menu-button" onClick={() => setMenuOpen(true)} />}
        {brand}
        {simulator && <Button href="/" type="link">{t('dashboard.title')}</Button>}
      </header>}
      {role && mobile && <Drawer title={brand} placement="right" width="min(290px, 90vw)"
        open={menuOpen} onClose={() => setMenuOpen(false)} className="mobile-sidebar"
        styles={{ body: { display: 'flex', flexDirection: 'column', padding: '12px 14px' } }}>
        {navigation}
      </Drawer>}
      <main className="workspace">
        {background && <img src={background} className="workspace-background" alt="" />}
        {guestChat ? <Simulator guest /> : simulator ? <Simulator /> :
        accountPage ? <AccountAccess /> :
          <Admin path={path} onRole={updateRole} branding={branding} onBrandingUpdate={setBranding}
            sidebarActions={sidebarActions} brandError={brandError} reloadBranding={loadBranding} />}</main>
    </Layout>
  </ConfigProvider>;
}

createRoot(document.getElementById('root')!).render(<App />);
