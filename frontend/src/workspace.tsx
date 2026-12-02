import { t } from './i18n';
import { useEffect, useState } from 'react';
import { DeleteOutlined } from '@ant-design/icons';
import { Alert, Button, Card, Checkbox, DatePicker, Form, Input, Modal, Popconfirm, Select, Space, Spin, Switch, Table, Tag, Typography } from 'antd';
import type { Dayjs } from 'dayjs';
import { api, errorText } from './api';
import { TablePagination, useTablePagination, type PageSize } from './table-pagination';
import { FormFields, kinds, type Choice, type EventType, type Field, type Kind, type Person } from './form-fields';
import { formatDate, formatNumber, InactiveEvent, NoResults, Reference, statuses, StatusTag, type RequestSummary, type Status } from './shared';

type RequestRow = RequestSummary & { id: number; person: string; created_at: string };
type DashboardData = {
  statuses: { status: Status; count: number }[];
  events: { id: number; name: string; count: number }[];
  oldest: RequestRow[];
  waiting: RequestRow[];
};

function Heading({ title, action }: { title: string; action?: React.ReactNode }) {
  return <div className="screen-heading"><Typography.Title level={1}>{title}</Typography.Title>{action}</div>;
}

export function Dashboard() {
  const [data, setData] = useState<DashboardData>();
  const [error, setError] = useState('');
  useEffect(() => { api<DashboardData>('/admin/dashboard').then(setData).catch(e => setError(errorText(e))); }, []);
  const counts = new Map(data?.statuses.map(row => [row.status, row.count]));
  function queue(title: string, items: RequestRow[], showCreated: boolean) {
    return <Card title={title}>
      {items.length ? <ul className="dashboard-queue">{items.map(row => <li key={row.id}>
        <a href={'/requests?request_id=' + row.id}><Reference value={row.reference} /> · {row.person}</a>
        <StatusTag status={row.status} />
        <div className="secondary">{row.event_type} <InactiveEvent active={row.event_active} /> · {formatDate(showCreated ? row.created_at : row.updated_at)}</div>
      </li>)}</ul> : <NoResults text={t('requests.empty')} />}
    </Card>;
  }
  return <>
    <Heading title={t('dashboard.title')} action={<Button type="primary" href="/requests">{t('dashboard.all_requests')}</Button>} />
    {error && <Alert type="error" showIcon message={error} />}
    {!data && !error && <Spin aria-label={t('dashboard.loading')} />}
    {data && <>
      <div className="status-grid">{(Object.keys(statuses) as Status[]).map(status =>
        <a className="status-card" key={status} href={'/requests?status=' + status}>
          <StatusTag status={status} />
          <strong>{formatNumber(counts.get(status) ?? 0)}</strong>
        </a>)}</div>
      <Card title={t('dashboard.requests_by_event')} className="dashboard-chart">
        {data.events.length ? <ul className="bar-chart">{data.events.map(row => <li key={row.id}>
          <a href={'/requests?event_type_id=' + row.id}>
            <span>{row.name}</span><strong>{formatNumber(row.count)}</strong>
            <span className="bar-track" aria-hidden="true">
              <span style={{ width: 100 * row.count / data.events[0].count + '%' }} />
            </span>
          </a>
        </li>)}</ul> : <NoResults text={t('requests.empty')} />}
      </Card>
      <div className="workspace-grid">
        {queue(t('dashboard.waiting'), data.waiting, false)}
        {queue(t('dashboard.oldest_active'), data.oldest, true)}
      </div>
    </>}
  </>;
}

type Audit = {
  id: number; target_id: number; actor: string; actor_type: string; action: string; occurred_at: string;
  old_status: Status | null; new_status: Status | null; event_type: string | null; reference: string | null;
};
type Actor = { key: string; name: string; actor_type: string };
type AuditFilters = { actor?: string; event_type_id?: number; from_date?: Dayjs; to_date?: Dayjs };
const actorTypes: Record<string, string> = { admin: t('actors.admin'), requester: t('actors.requester'), user: t('audit.user'), system: t('actors.system') };
const actionNames: Record<string, string> = {
  request_created: t('requests.create'), status_changed: t('requests.update_status'),
  form_published: t('audit.form_published'), event_archived: t('audit.event_deactivated'), event_deleted: t('audit.event_deleted'),
  event_activated: t('audit.event_activated'), event_deactivated: t('audit.event_deactivated'), request_deleted: t('requests.delete'),
  person_created: t('audit.person_created'), person_updated: t('audit.person_updated'), branding_updated: t('audit.branding_updated'),
  account_verification_requested: t('accounts.verification_requested'),
  account_role_changed: t('accounts.role_changed'), delivery_settings_changed: t('delivery.settings_changed'),
  account_approved: t('accounts.approve'), account_declined: t('accounts.decline'),
  account_approved_without_email: t('accounts.approved_without_email'),
  phone_link_changed: t('whatsapp.phone_updated'),
};

export function AuditLogs() {
  const [actors, setActors] = useState<Actor[]>([]);
  const [events, setEvents] = useState<EventType[]>([]);
  const [filters, setFilters] = useState<AuditFilters>({});
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<PageSize>(10);
  const [result, setResult] = useState({ rows: [] as Audit[], has_more: false });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [optionsError, setOptionsError] = useState('');
  const [form] = Form.useForm<AuditFilters>();
  useEffect(() => {
    Promise.all([api<Actor[]>('/admin/audit-actors'), api<EventType[]>('/admin/event-types')])
      .then(([users, types]) => { setActors(users); setEvents(types); })
      .catch(e => setOptionsError(errorText(e)));
  }, []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    const params = new URLSearchParams();
    if (filters.actor) params.set('actor', filters.actor);
    if (filters.event_type_id) params.set('event_type_id', String(filters.event_type_id));
    if (filters.from_date) params.set('from_date', filters.from_date.format('YYYY-MM-DD'));
    if (filters.to_date) params.set('to_date', filters.to_date.format('YYYY-MM-DD'));
    params.set('page', String(page));
    params.set('page_size', String(pageSize));
    api<typeof result>('/admin/audit-logs?' + params)
      .then(value => { if (active) setResult(value); })
      .catch(e => { if (active) { setError(errorText(e)); setResult({ rows: [], has_more: false }); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filters, page, pageSize]);
  function applyFilters(values: AuditFilters) {
    setPage(1);
    setFilters(values);
  }
  return <>
    <Heading title={t('audit.title')} />
    {optionsError && <Alert className="notice" type="error" showIcon message={optionsError} />}
    <Card className="notice">
      <Form form={form} layout="vertical" onFinish={applyFilters}>
        <div className="filter-grid">
          <Form.Item name="actor" label={t('audit.actor')}>
            <Select allowClear virtual={false} placeholder={t('audit.all_users')} options={actors.map(actor => ({
              value: actor.key, label: actor.actor_type === 'system' ? actor.name : actor.name + ' · ' + actorTypes[actor.actor_type],
            }))} />
          </Form.Item>
          <Form.Item name="event_type_id" label={t('events.type')}>
            <Select allowClear virtual={false} placeholder={t('audit.all_events')} options={events.map(row => ({ value: row.id, label: row.name }))} />
          </Form.Item>
          <Form.Item name="from_date" label={t('audit.from_date')}><DatePicker format="DD/MM/YYYY" className="full-width" /></Form.Item>
          <Form.Item name="to_date" label={t('audit.to_date')}><DatePicker format="DD/MM/YYYY" className="full-width" /></Form.Item>
        </div>
        <Space><Button type="primary" htmlType="submit" loading={loading}>{t('common.filter')}</Button>
          <Button onClick={() => { form.resetFields(); applyFilters({}); }}>{t('common.clear_filters')}</Button></Space>
      </Form>
    </Card>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    <Card className="table-card" styles={{ body: { padding: 0 } }}>
      <Table rowKey="id" dataSource={result.rows} loading={loading} pagination={false} scroll={{ x: 850 }}
        footer={() => <TablePagination page={page} pageSize={pageSize} hasNext={result.has_more}
          loading={loading} onPage={setPage} onPageSize={size => { setPageSize(size); setPage(1); }} />}
        locale={{ emptyText: <NoResults text={t('audit.empty')} /> }}
        columns={[
          { title: t('audit.timestamp'), dataIndex: 'occurred_at', render: formatDate },
          { title: t('audit.user'), dataIndex: 'actor' },
          { title: t('audit.action'), dataIndex: 'action', render: (value: string) => actionNames[value] ?? t('audit.activity') },
          { title: t('events.type'), dataIndex: 'event_type', render: value => value ?? '—' },
          { title: t('audit.record'), dataIndex: 'reference', render: (value, row) => value ?
            <Reference value={value} /> : formatNumber(row.target_id) },
          { title: t('audit.status_change'), render: (_, row) => <Space wrap>
            {row.old_status && <StatusTag status={row.old_status} />}
            {row.new_status ? <StatusTag status={row.new_status} /> : '—'}
          </Space> },
        ]} />
    </Card>
  </>;
}

export function People({ csrf, canManage }: { csrf: string; canManage: boolean }) {
  const [items, setItems] = useState<Person[]>([]);
  const [editing, setEditing] = useState<Person | 'new' | null>(null);
  const [loading, setLoading] = useState(true);
  const pagination = useTablePagination(items, loading);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [form] = Form.useForm<{ name: string }>();
  const [linking, setLinking] = useState<Person>();
  const [phone, setPhone] = useState('');
  async function load() {
    setLoading(true);
    setError('');
    try { setItems(await api<Person[]>('/admin/people')); }
    catch (e) { setError(errorText(e)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  function open(item: Person | 'new') {
    setSaveError('');
    form.setFieldsValue({ name: item === 'new' ? '' : item.name });
    setEditing(item);
  }
  async function save(values: { name: string }) {
    if (!editing) return;
    setSaving(true);
    setSaveError('');
    try {
      await api(editing === 'new' ? '/admin/people' : '/admin/people/' + editing.id, {
        method: editing === 'new' ? 'POST' : 'PATCH', body: values, csrf,
      });
      setEditing(null);
      await load();
    } catch (e) { setSaveError(errorText(e)); }
    finally { setSaving(false); }
  }
  async function savePhone() {
    if (!linking) return;
    setSaving(true);
    setSaveError('');
    try {
      await api('/admin/people/' + linking.id + '/whatsapp', {
        method: 'PUT', body: { phone: phone.trim() }, csrf,
      });
      setLinking(undefined);
      await load();
    } catch (e) { setSaveError(errorText(e)); }
    finally { setSaving(false); }
  }
  return <>
    <Heading title={t('people.title')} action={canManage && <Button type="primary" onClick={() => open('new')}>{t('audit.person_created')}</Button>} />
    {error && <Alert className="notice" type="error" message={error} showIcon />}
    <Card className="table-card" styles={{ body: { padding: 0 } }}>
      <Table rowKey="id" dataSource={pagination.rows} loading={loading} pagination={false} footer={() => pagination.footer} columns={[
        { title: t('common.name'), dataIndex: 'name' },
        ...(canManage ? [
          { title: t('whatsapp.person_phone'), render: (_: unknown, row: Person) => <bdi dir="ltr">{row.phone ?? '—'}</bdi> },
          { title: t('common.actions'), render: (_: unknown, row: Person) => <Space wrap>
            <Button type="link" onClick={() => open(row)}>{t('common.edit')}</Button>
            <Button type="link" onClick={() => { setSaveError(''); setPhone(row.phone ?? ''); setLinking(row); }}>
              {t('whatsapp.person_phone')}
            </Button>
          </Space> },
        ] : []),
      ]} locale={{ emptyText: <NoResults text={t('people.empty')} /> }} />
    </Card>
    <Modal open={editing !== null} title={editing === 'new' ? t('audit.person_created') : t('people.edit_details')} onOk={form.submit}
      okText={t('common.save')} cancelText={t('common.cancel')} confirmLoading={saving} onCancel={() => { if (!saving) setEditing(null); }} forceRender>
      {saveError && <Alert className="notice" type="error" showIcon message={saveError} />}
      <Form layout="vertical" form={form} onFinish={save}>
        <Form.Item label={t('people.full_name')} name="name" rules={[{ required: true, whitespace: true, message: t('people.name_required') }]}>
          <Input maxLength={120} />
        </Form.Item>
      </Form>
    </Modal>
    <Modal open={Boolean(linking)} title={t('whatsapp.person_phone')} onOk={savePhone}
      okText={t('common.save')} cancelText={t('common.cancel')} confirmLoading={saving}
      onCancel={() => { if (!saving) setLinking(undefined); }}>
      {saveError && <Alert className="notice" type="error" showIcon message={saveError} />}
      <Input aria-label={t('whatsapp.person_phone')} placeholder={t('whatsapp.phone_hint')}
        value={phone} dir="ltr" maxLength={16} onChange={event => setPhone(event.target.value)} />
    </Modal>
  </>;
}

const newId = (prefix: string) => prefix + '_' + crypto.randomUUID().replaceAll('-', '');
const newChoice = (): Choice => ({ id: newId('c'), label: '' });
const newField = (): Field => ({ id: newId('f'), label: '', kind: 'text', required: true, choices: [] });

export function EventTypes({ csrf, canManage }: { csrf: string; canManage: boolean }) {
  const [items, setItems] = useState<EventType[]>([]);
  const [active, setActive] = useState<EventType | 'new' | null>(null);
  const [name, setName] = useState('');
  const [fields, setFields] = useState<Field[]>([]);
  const [loading, setLoading] = useState(true);
  const pagination = useTablePagination(items, loading);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editError, setEditError] = useState('');
  const [discard, setDiscard] = useState<EventType>();
  const [deleteId, setDeleteId] = useState<number>();
  const [deleteRequests, setDeleteRequests] = useState(false);
  const [deleteResult, setDeleteResult] = useState('');
  async function load() {
    setLoading(true);
    setError('');
    try { setItems(await api<EventType[]>('/admin/event-types')); }
    catch (e) { setError(errorText(e)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  function open(item: EventType | 'new') {
    setEditError('');
    setName(item === 'new' ? '' : item.draft_name ?? item.name);
    setFields(item === 'new' ? [] : item.draft_definition ?? item.live_definition ?? []);
    setActive(item);
  }
  function change(id: string, patch: Partial<Field>) {
    setFields(fields.map(field => field.id === id ? { ...field, ...patch } : field));
  }
  function move(index: number, offset: number) {
    const result = [...fields];
    [result[index], result[index + offset]] = [result[index + offset], result[index]];
    setFields(result);
  }
  async function save(publish: boolean) {
    if (!active) return;
    setEditError('');
    if (!name.trim()) { setEditError(t('events.name_required')); return; }
    if (publish && !fields.length) { setEditError(t('events.field_required')); return; }
    setBusy(true);
    try {
      const body = { name, definition: fields, revision: active === 'new' ? undefined : active.revision };
      if (active === 'new') {
        await api(publish ? '/admin/event-types/publish' : '/admin/event-types', { method: 'POST', body, csrf });
      } else {
        await api('/admin/event-types/' + active.id + (publish ? '/publish' : '/draft'), {
          method: publish ? 'POST' : 'PUT', body, csrf,
        });
      }
      setActive(null);
      await load();
    } catch (e) { setEditError(errorText(e)); }
    finally { setBusy(false); }
  }
  async function changeActivation(row: EventType, enabled: boolean) {
    setBusy(true);
    setError('');
    setDeleteResult('');
    try {
      await api('/admin/event-types/' + row.id + '/activation', {
        method: 'PATCH', body: { revision: row.revision, active: enabled }, csrf,
      });
      await load();
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  async function deleteEvent(row: EventType) {
    setBusy(true);
    setError('');
    setDeleteResult('');
    try {
      const result = await api<{ deleted_requests: number }>('/admin/event-types/' + row.id, {
        method: 'DELETE', body: { delete_requests: deleteRequests }, csrf,
      });
      setDeleteResult(deleteRequests ? t('events.deleted_with_count', { count: formatNumber(result.deleted_requests) }) :
        t('events.deleted'));
      await load();
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); setDeleteId(undefined); }
  }
  async function discardDraft() {
    if (!discard) return;
    setBusy(true);
    setError('');
    try {
      await api('/admin/event-types/' + discard.id + '/draft', {
        method: 'DELETE', body: { revision: discard.revision }, csrf,
      });
      setDiscard(undefined);
      await load();
    } catch (e) { setError(errorText(e)); setDiscard(undefined); }
    finally { setBusy(false); }
  }
  return <>
    <Heading title={t('events.title')} action={canManage && <Button type="primary" onClick={() => open('new')}>{t('events.new')}</Button>} />
    {deleteResult && <Alert type="success" className="notice" showIcon message={deleteResult} />}
    {error && <Alert type="error" className="notice" showIcon message={error} />}
    <Card className="table-card" styles={{ body: { padding: 0 } }}>
      <Table rowKey="id" dataSource={pagination.rows} loading={loading} pagination={false} footer={() => pagination.footer} scroll={{ x: 620 }}
        locale={{ emptyText: <NoResults text={t('events.empty')} /> }} columns={[
          { title: t('common.name'), dataIndex: 'name' },
          { title: t('events.live_version'), render: (_, row) => row.live_version === null ? '—' : formatNumber(row.live_version) },
          { title: t('common.status'), render: (_, row) => <Space wrap>
            <Switch checked={row.active} aria-label={t('events.activation_label', { name: row.name })}
              checkedChildren={t('events.active')} unCheckedChildren={t('events.inactive')} disabled={busy || !canManage}
              onChange={enabled => changeActivation(row, enabled)} />
            {row.draft_definition && <Tag color="gold">{t('events.draft')}</Tag>}
          </Space> },
          ...(canManage ? [{ title: t('common.actions'), render: (_: unknown, row: EventType) => <Space wrap>
            <Button type="link" onClick={() => open(row)}>{t('common.edit')}</Button>
            {row.draft_definition && <Button type="link" onClick={() => setDiscard(row)}>{t('events.discard_draft')}</Button>}
            <Popconfirm title={t('common.confirm_question')}
              description={<Space direction="vertical" className="delete-confirmation">
                <span>{t('events.delete_description')}</span>
                <Checkbox checked={deleteRequests} disabled={busy} onChange={event => setDeleteRequests(event.target.checked)}>{t('events.delete_linked_requests')}</Checkbox>
              </Space>}
              open={deleteId === row.id} onOpenChange={open => {
                if (busy) return;
                setDeleteId(open ? row.id : undefined);
                if (open) setDeleteRequests(false);
              }}
              okText={t('common.yes')} cancelText={t('common.no')} onConfirm={() => deleteEvent(row)} onCancel={() => setDeleteId(undefined)}
              okButtonProps={{ danger: true, loading: busy }} cancelButtonProps={{ disabled: busy }}>
              <Button type="text" danger disabled={busy} icon={<DeleteOutlined />}
                aria-label={t('audit.event_deleted')} title={t('audit.event_deleted')} />
            </Popconfirm>
          </Space> }] : []),
        ]} />
    </Card>
    <Modal open={active !== null} title={active === 'new' ? t('events.new') : t('events.edit')}
      width={1080} onCancel={() => { if (!busy) setActive(null); }} destroyOnHidden
      footer={<Space wrap>
        <Button disabled={busy} onClick={() => setActive(null)}>{t('common.cancel')}</Button>
        <Button disabled={busy} onClick={() => save(false)}>{t('events.save_draft')}</Button>
        <Button type="primary" loading={busy} onClick={() => save(true)}>{t('events.publish')}</Button>
      </Space>}>
      {editError && <Alert showIcon type="error" className="notice" message={editError} />}
      <div className="workspace-grid builder">
        <section>
          <label htmlFor="event-name">{t('events.name')}</label>
          <Input className="notice" id="event-name" value={name} maxLength={120} onChange={e => setName(e.target.value)} />
          <Button className="notice" disabled={fields.length >= 40} onClick={() => setFields([...fields, newField()])}>{t('fields.add')}</Button>
          {fields.map((field, index) => <Card key={field.id} size="small" className="notice">
            <Space direction="vertical" className="full-width">
              <Input aria-label={t('fields.label')} placeholder={t('fields.label')} value={field.label}
                maxLength={120} onChange={e => change(field.id, { label: e.target.value })} />
              <Select aria-label={t('fields.kind')} virtual={false} className="full-width" value={field.kind}
                options={Object.entries(kinds).map(([value, label]) => ({ value, label }))}
                onChange={(kind: Kind) => change(field.id, { kind, choices: kind === 'select' ? [newChoice()] : [] })} />
              <Space><Switch aria-label={t('fields.required_toggle')} checked={field.required} onChange={required => change(field.id, { required })} />{t('fields.required_toggle')}</Space>
              {field.choices.map(choice => <Space key={choice.id}>
                <Input aria-label={t('fields.choice_label')} placeholder={t('fields.choice_label')} value={choice.label} maxLength={120}
                  onChange={e => change(field.id, { choices: field.choices.map(item => item.id === choice.id ? { ...item, label: e.target.value } : item) })} />
                <Button danger disabled={field.choices.length === 1}
                  onClick={() => change(field.id, { choices: field.choices.filter(item => item.id !== choice.id) })}>{t('common.remove')}</Button>
              </Space>)}
              {field.kind === 'select' && <Button disabled={field.choices.length >= 30}
                onClick={() => change(field.id, { choices: [...field.choices, newChoice()] })}>{t('fields.add_choice')}</Button>}
              <Space wrap>
                <Button disabled={index === 0} onClick={() => move(index, -1)}>{t('fields.move_up')}</Button>
                <Button disabled={index === fields.length - 1} onClick={() => move(index, 1)}>{t('fields.move_down')}</Button>
                <Button danger onClick={() => setFields(fields.filter(item => item.id !== field.id))}>{t('fields.remove')}</Button>
              </Space>
            </Space>
          </Card>)}
        </section>
        <Card size="small" title={t('common.preview')}>
          {fields.length ? <Form layout="vertical"><FormFields fields={fields} /></Form> :
            <NoResults text={t('fields.empty_preview')} />}
        </Card>
      </div>
    </Modal>
    <Modal open={Boolean(discard)} title={t('events.discard_draft')}
      onCancel={() => { if (!busy) setDiscard(undefined); }} onOk={discardDraft}
      okText={t('common.confirm')} cancelText={t('common.cancel')} confirmLoading={busy}>{t('events.discard_description')}</Modal>
  </>;
}
