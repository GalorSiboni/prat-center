import { ExcelExport } from './excel-export';
import { isolateReference, t } from './i18n';
import { useEffect, useRef, useState } from 'react';
import { DeleteOutlined } from '@ant-design/icons';
import { createPortal } from 'react-dom';
import {
  Alert, Button, Card, Descriptions, Drawer, Form, Input, Popconfirm, Select, Space, Spin,
  Table, Tabs, Timeline, Typography,
} from 'antd';
import { api, ApiError, errorText } from './api';
import { UserAccounts, type Role, type Session } from './accounts';
import { Dashboard, AuditLogs, EventTypes, People } from './workspace';
import { NewRequest } from './request-form';
import { useTablePagination } from './table-pagination';
import { BrandingSettings, type Branding } from './branding';
import { FormFields, serializeAnswers, type EventType, type Field, type FieldValue } from './form-fields';
import {
  answerText, formatDate, formatNumber, InactiveEvent, NoResults, Reference, ReferenceMessage, statuses, StatusTag,
  type Answer, type RequestSummary, type Status,
} from './shared';

type Row = RequestSummary & { id: number; person: string; created_at: string };
type Detail = Row & {
  version: number;
  chat_phone: string | null;
  personal_number: string | null;
  unit: string | null;
  answers: Answer[];
  allowed_statuses: Status[];
  review_fields: Field[] | null;
  history: {
    action: string;
    occurred_at: string;
    old_status: Status | null;
    new_status: Status;
    actor_name: string | null;
  }[];
};

function Login({ onLogin }: { onLogin: (session: Session) => void }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function login(body: { username: string; password: string }) {
    setBusy(true);
    setError('');
    try {
      onLogin(await api<Session>('/auth/login', { method: 'POST', body }));
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  return <Card className="login-card">
    <Typography.Title level={1}>{t('auth.login_title')}</Typography.Title>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    <Form layout="vertical" onFinish={login} requiredMark={false}>
      <Form.Item name="username" label={t('auth.username')} rules={[{ required: true, message: t('auth.username_required') }]}>
        <Input autoComplete="username" />
      </Form.Item>
      <Form.Item name="password" label={t('auth.password')} rules={[{ required: true, message: t('auth.password_required') }]}>
        <Input.Password autoComplete="current-password" visibilityToggle={false} />
      </Form.Item>
      <Button type="primary" htmlType="submit" loading={busy} block>{t('auth.login')}</Button>
    </Form>
    <Button type="link" href="/signup">{t('accounts.signup')}</Button>
  </Card>;
}

export function Admin({ path, branding, onBrandingUpdate, brandError, reloadBranding, sidebarActions, onRole }: {
  path: string; branding: Branding | null; onBrandingUpdate: (value: Branding) => void;
  brandError: string; reloadBranding: () => void; sidebarActions: HTMLDivElement | null; onRole: (role: Role | null) => void;
}) {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  function setIdentity(value: Session | null) {
    setSession(value);
    onRole(value?.role ?? null);
  }
  const [sessionError, setSessionError] = useState('');
  const [logoutError, setLogoutError] = useState('');
  const [logoutBusy, setLogoutBusy] = useState(false);
  function loadSession() {
    setSessionError('');
    setSession(undefined);
    api<Session>('/auth/session').then(setIdentity).catch(error => {
      if (error instanceof ApiError && error.status === 401) setIdentity(null);
      else setSessionError(errorText(error));
    });
  }
  useEffect(loadSession, []);
  if (sessionError) return <Alert type="error" showIcon message={sessionError}
    action={<Button onClick={loadSession}>{t('common.retry')}</Button>} />;
  if (session === undefined) return <Spin aria-label={t('auth.loading_session')} />;
  if (session === null) return <Login onLogin={setIdentity} />;
  const { csrf, role } = session;
  async function logout() {
    if (!csrf) return;
    setLogoutBusy(true);
    setLogoutError('');
    try {
      await api('/auth/logout', { method: 'POST', csrf });
      setIdentity(null);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setIdentity(null);
      else setLogoutError(errorText(failure));
    } finally {
      setLogoutBusy(false);
    }
  }
  return <>
    {sidebarActions && createPortal(
      <Button type="text" danger onClick={logout} loading={logoutBusy}>{t('auth.logout')}</Button>,
      sidebarActions,
    )}
    {logoutError && <Alert type="error" showIcon message={logoutError} className="notice" />}
    {path === '/requests' ? <Requests csrf={csrf} role={role} onLogout={() => setIdentity(null)} /> :
      path === '/audit' && role === 'admin' ? <AuditLogs /> :
      path === '/people' ? <People csrf={csrf} canManage={role === 'admin'} /> :
      path === '/event-types' ? <EventTypes csrf={csrf} canManage={role === 'admin'} /> :
      path === '/manage' && role === 'admin' ? <Tabs items={[
        { key: 'branding', label: t('branding.name_and_logo'), children:
          <BrandingSettings csrf={csrf} branding={branding} onUpdate={onBrandingUpdate}
            loadError={brandError} onRetry={reloadBranding} /> },
        { key: 'accounts', label: t('accounts.title'), children: <UserAccounts csrf={csrf} /> },
      ]} /> : <Dashboard />}
  </>;
}

function Requests({ csrf, role, onLogout }: { csrf: string; role: Role; onLogout: () => void }) {
  const initial = new URLSearchParams(window.location.search);
  const initialStatus = initial.get('status');
  const initialEvent = Number(initial.get('event_type_id'));
  const [filters, setFilters] = useState({
    status: initialStatus && Object.hasOwn(statuses, initialStatus) ? initialStatus as Status : undefined,
    eventType: Number.isSafeInteger(initialEvent) && initialEvent > 0 ? initialEvent : undefined,
    query: initial.get('q') ?? '',
  });
  const [query, setQuery] = useState(filters.query);
  const [events, setEvents] = useState<EventType[]>([]);
  const [creating, setCreating] = useState(false);
  const [optionsError, setOptionsError] = useState('');
  const refreshSequence = useRef(0);
  const [rows, setRows] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const pagination = useTablePagination(rows, loading);
  function applyFilters(next: typeof filters) {
    pagination.reset();
    setFilters(next);
  }
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<number | null>(() => {
    const item = Number(initial.get('request_id'));
    return Number.isSafeInteger(item) && item > 0 ? item : null;
  });
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailError, setDetailError] = useState('');
  const [status, setStatus] = useState<Status>();
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState<number | null>(null);

  function handleError(failure: unknown, display: (message: string) => void) {
    if (failure instanceof ApiError && failure.status === 401) onLogout();
    else display(errorText(failure));
  }

  async function refresh() {
    const sequence = ++refreshSequence.current;
    setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams();
      if (filters.status) params.set('status', filters.status);
      if (filters.eventType) params.set('event_type_id', String(filters.eventType));
      if (filters.query) params.set('q', filters.query);
      const results = await api<Row[]>('/admin/requests?' + params);
      if (sequence === refreshSequence.current) setRows(results);
    } catch (failure) {
      if (sequence === refreshSequence.current) handleError(failure, setError);
    } finally {
      if (sequence === refreshSequence.current) setLoading(false);
    }
  }
  useEffect(() => {
    void refresh();
    return () => { refreshSequence.current++; };
  }, [filters]);
  useEffect(() => {
    api<EventType[]>('/admin/event-types').then(setEvents).catch(failure => handleError(failure, setOptionsError));
  }, []);

  useEffect(() => {
    setDetail(null);
    setDetailError('');
    setStatus(undefined);
    if (selected === null) return;
    let active = true;
    api<Detail>('/admin/requests/' + selected).then(value => {
      if (active) setDetail(value);
    }).catch(failure => {
      if (active) handleError(failure, setDetailError);
    });
    return () => { active = false; };
  }, [selected]);

  async function deleteRequest(id: number) {
    setDeleting(id);
    setError('');
    try {
      await api('/admin/requests/' + id, { method: 'DELETE', csrf });
      if (selected === id) setSelected(null);
      await refresh();
    } catch (failure) {
      handleError(failure, setError);
    } finally {
      setDeleting(null);
    }
  }

  async function save(values: Record<string, FieldValue>) {
    if (!detail || !status) return;
    setSaving(true);
    setDetailError('');
    try {
      await api('/admin/requests/' + detail.id + '/status', {
        method: 'PATCH', csrf, body: {
          status, expected_status: detail.status,
          answers: detail.review_fields && status !== 'cancelled' ? serializeAnswers(detail.review_fields, values) : undefined,
        },
      });
      setStatus(undefined);
      setDetail(await api<Detail>('/admin/requests/' + detail.id));
      void refresh();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        try {
          setDetail(await api<Detail>('/admin/requests/' + detail.id));
          setStatus(undefined);
          void refresh();
        } catch (refreshFailure) {
          handleError(refreshFailure, setDetailError);
        }
      }
      handleError(failure, setDetailError);
    } finally {
      setSaving(false);
    }
  }

  return <>
    <div className="screen-heading">
      <Typography.Title level={1}>{t('requests.incoming')}</Typography.Title>
      <Space wrap>
        <ExcelExport path="/admin/requests" filename="requests"
          filters={{ status: filters.status, event_type_id: filters.eventType, q: filters.query }} />
        <Button onClick={refresh} loading={loading}>{t('common.refresh')}</Button>
        {role !== 'viewer' && <Button type="primary" onClick={() => setCreating(true)}>{t('requests.create')}</Button>}
      </Space>
    </div>
    {optionsError && <Alert type="error" showIcon message={optionsError} className="notice" />}
    <Card className="notice">
      <Form layout="vertical" onFinish={() => applyFilters({ ...filters, query })}>
        <div className="filter-grid">
          <Form.Item label={t('common.search')} htmlFor="request-search">
            <Input id="request-search" value={query} maxLength={120} placeholder={t('requests.search_placeholder')}
              onChange={event => setQuery(event.target.value)} />
          </Form.Item>
          <Form.Item label={t('common.status')} htmlFor="status-filter">
            <Select id="status-filter" aria-label={t('common.status')} allowClear virtual={false} value={filters.status}
              onChange={status => applyFilters({ ...filters, status })}
              options={Object.entries(statuses).map(([value, status]) => ({ value, label: status.label }))} />
          </Form.Item>
          <Form.Item label={t('events.type')} htmlFor="event-filter">
            <Select id="event-filter" aria-label={t('events.type')} allowClear virtual={false} value={filters.eventType}
              onChange={eventType => applyFilters({ ...filters, eventType })}
              options={events.map(event => ({ value: event.id, label: event.name }))} />
          </Form.Item>
        </div>
        <Space><Button htmlType="submit">{t('common.search')}</Button>
          <Button onClick={() => { setQuery(''); applyFilters({ status: undefined, eventType: undefined, query: '' }); }}>{t('common.clear_filters')}</Button></Space>
      </Form>
    </Card>
    {creating && <NewRequest csrf={csrf} onClose={() => setCreating(false)} onCreated={id => {
      setCreating(false);
      setSelected(id);
      void refresh();
    }} />}
    {error && <Alert type="error" showIcon message={error} className="notice" />}
    <Card className="table-card" styles={{ body: { padding: 0 } }}>
      <Table rowKey="id" dataSource={pagination.rows} loading={loading} pagination={false} footer={() => pagination.footer}
        scroll={{ x: 690 }} locale={{ emptyText: <NoResults text={t('requests.empty')} /> }}
        columns={[
          { title: t('requests.reference'), dataIndex: 'reference', render: (value: string, row: Row) =>
            <Button type="link" className="row-link" onClick={() => setSelected(row.id)}>
              <Reference value={value} />
            </Button> },
          { title: t('common.name'), dataIndex: 'person' },
          { title: t('events.type'), dataIndex: 'event_type', render: (name: string, row: Row) =>
            <Space>{name}<InactiveEvent active={row.event_active} /></Space> },
          { title: t('common.status'), dataIndex: 'status', render: (value: Status) => <StatusTag status={value} /> },
          { title: t('common.updated_at'), dataIndex: 'updated_at', render: formatDate },
          ...(role === 'admin' ? [{ title: t('common.actions'), width: 86, render: (_: unknown, row: Row) =>
            <Popconfirm title={t('common.confirm_question')}
              description={<ReferenceMessage message="requests.delete_description" reference={row.reference} />}
              okText={t('common.yes')} cancelText={t('common.no')} onConfirm={() => deleteRequest(row.id)}
              okButtonProps={{ danger: true, loading: deleting === row.id }}
              cancelButtonProps={{ disabled: deleting === row.id }}>
              <Button type="text" danger icon={<DeleteOutlined />} disabled={deleting !== null}
                aria-label={t('requests.delete_label', { reference: isolateReference(row.reference) })} title={t('requests.delete')} />
            </Popconfirm> }] : []),
        ]} />
    </Card>
    <Drawer title={detail ? <ReferenceMessage message="requests.details_title" reference={detail.reference} /> : t('requests.details')}
      placement="left" width="min(520px, 100vw)" open={selected !== null}
      onClose={() => { if (!saving) setSelected(null); }} closable={!saving}>
      {detailError && <Alert type="error" showIcon message={detailError} className="notice" />}
      {!detail && !detailError && <Spin aria-label={t('requests.loading_details')} />}
      {detail && <Space direction="vertical" size="large" className="full-width">
        <Descriptions column={1} size="small" items={[
          { key: 'person', label: t('common.name'), children: detail.person },
          ...(detail.chat_phone ? [{ key: 'phone', label: t('chat.phone'), children: <bdi dir="ltr">{detail.chat_phone}</bdi> }] : []),
          ...(detail.personal_number ? [{ key: 'personal-number', label: t('people.personal_number'),
            children: <bdi dir="ltr">{detail.personal_number}</bdi> }] : []),
          ...(detail.unit ? [{ key: 'unit', label: t('people.unit'), children: detail.unit }] : []),
          { key: 'event', label: t('events.type'), children: <Space>{detail.event_type}<InactiveEvent active={detail.event_active} /></Space> },
          { key: 'status', label: t('common.status'), children: <StatusTag status={detail.status} /> },
          { key: 'date', label: t('requests.created_at'), children: formatDate(detail.created_at) },
          { key: 'version', label: t('events.form_version'), children: formatNumber(detail.version) },
        ]} />
        <section>
          <Typography.Title level={3}>{t('requests.answers')}</Typography.Title>
          <Descriptions column={1} size="small" items={detail.answers.map((answer, index) => ({
            key: index, label: answer.label, children: <span className="request-answer">{answerText(answer)}</span>,
          }))} />
        </section>
        {role === 'admin' && detail.allowed_statuses.length > 0 && <Form key={detail.id + ':' + detail.status} layout="vertical" onFinish={save} disabled={saving}>
          {detail.review_fields && status !== 'cancelled' && <>
            <Typography.Title level={3}>{t('requests.review_form')}</Typography.Title>
            <FormFields fields={detail.review_fields} />
          </>}
          <Form.Item label={t('requests.new_status')} htmlFor="new-status">
            <Select virtual={false} id="new-status" aria-label={t('requests.new_status')} value={status} onChange={setStatus} placeholder={t('requests.choose_status')}
              disabled={saving}
              options={detail.allowed_statuses.map(value => ({ value, label: statuses[value].label }))} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={saving} disabled={!status}>{detail.review_fields && status !== 'cancelled' ? t('requests.approve') : t('requests.update_status')}</Button>
        </Form>}
        <section>
          <Typography.Title level={3}>{t('requests.status_history')}</Typography.Title>
          <Timeline items={detail.history.map(event => ({ children: <>
            <div>{event.action === 'request_created' ? t('requests.created') : t('requests.status_updated')}{' '}
              {event.old_status && <StatusTag status={event.old_status} />}
              <StatusTag status={event.new_status} /></div>
            <Typography.Text type="secondary">{formatDate(event.occurred_at)} · {event.actor_name ?? t('actors.requester')}</Typography.Text>
          </> }))} />
        </section>
      </Space>}
    </Drawer>
  </>;
}
