import { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, Input, Select, Space, Table, Typography } from 'antd';
import { api, errorText } from './api';
import { t } from './i18n';
import { formatNumber, NoResults } from './shared';
import { useTablePagination } from './table-pagination';

export type Role = 'admin' | 'viewer' | 'creator';
export type Session = { csrf: string; role: Role };
type AssignableRole = Exclude<Role, 'admin'>;
type Account = { id: number; email: string; role: AssignableRole | 'pending'; verified_at: string | null };
type Usage = {
  alert_email: string; whatsapp: number; whatsapp_limit: number;
  email_day: number; email_day_limit: number; email_month: number; email_month_limit: number;
};

export function AccountAccess({ verify }: { verify: boolean }) {
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [busy, setBusy] = useState(false);
  const token = new URLSearchParams(window.location.hash.slice(1)).get('token');
  async function submit(body: { email: string; password: string } | { token: string }) {
    setBusy(true);
    setError('');
    try {
      await api(verify ? '/auth/verify' : '/auth/signup', { method: 'POST', body });
      if (verify) window.history.replaceState(null, '', '/verify-email');
      setSuccess(true);
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return <Card className="login-card">
    <Typography.Title level={1}>{t(verify ? 'accounts.verification_title' : 'accounts.signup')}</Typography.Title>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    {success && <Alert className="notice" type="success" showIcon message={t(verify ? 'accounts.verified' : 'accounts.signup_sent')} />}
    {!success && (verify ? token ? <Button type="primary" block loading={busy}
      onClick={() => submit({ token })}>{t('accounts.verify')}</Button>
      : <Alert type="error" showIcon message={t('accounts.invalid_verification')} />
      : <Form layout="vertical" onFinish={submit}>
        <Form.Item name="email" label={t('accounts.email')}
          rules={[{ required: true, type: 'email', message: t('accounts.invalid_email') }]}>
          <Input type="email" dir="ltr" autoComplete="email" maxLength={254} />
        </Form.Item>
        <Form.Item name="password" label={t('auth.password')}
          rules={[{ required: true, min: 12, message: t('accounts.password_length') }]}>
          <Input.Password autoComplete="new-password" maxLength={128} />
        </Form.Item>
        <Button type="primary" htmlType="submit" block loading={busy}>{t('accounts.signup')}</Button>
      </Form>)}
    <Button type="link" href="/">{t('auth.login')}</Button>
  </Card>;
}

export function UserAccounts({ csrf }: { csrf: string }) {
  const [rows, setRows] = useState<Account[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<number>();
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [chosenRoles, setChosenRoles] = useState<Partial<Record<number, AssignableRole>>>({});
  const pagination = useTablePagination(rows, loading);
  async function load() {
    setLoading(true);
    setError('');
    try { setRows(await api<Account[]>('/admin/accounts')); }
    catch (failure) { setError(errorText(failure)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  async function accountAction(id: number, role?: AssignableRole) {
    setError('');
    setSuccess('');
    setBusy(id);
    try {
      const route = '/admin/accounts/' + id;
      await api(role ? route : route + '/verification', role
        ? { method: 'PATCH', body: { role }, csrf }
        : { method: 'POST', csrf });
      await load();
      setSuccess(t(role ? 'accounts.role_saved' : 'accounts.verification_resent'));
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(undefined); }
  }
  return <Card title={t('accounts.title')} extra={
    <Button onClick={load} loading={loading} disabled={busy !== undefined}>{t('common.refresh')}</Button>}>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    {success && <Alert className="notice" type="success" showIcon message={success} />}
    <Table rowKey="id" loading={loading} dataSource={pagination.rows} pagination={false}
      footer={() => pagination.footer} scroll={{ x: 740 }}
      locale={{ emptyText: <NoResults text={t('accounts.empty')} /> }}
      columns={[
        { title: t('accounts.email'), render: (_, row) => <bdi dir="ltr">{row.email}</bdi> },
        { title: t('common.status'), render: (_, row) => t(!row.verified_at ? 'accounts.awaiting_verification' :
          row.role === 'pending' ? 'accounts.awaiting_approval' : 'accounts.' + row.role) },
        { title: t('accounts.role'), render: (_, row) => <Select
          aria-label={t('accounts.choose_role') + ' ' + row.email}
          placeholder={t('accounts.choose_role')} virtual={false} className="full-width"
          value={chosenRoles[row.id] ?? (row.role === 'pending' ? undefined : row.role)}
          disabled={!row.verified_at || busy !== undefined}
          onChange={role => setChosenRoles(current => ({ ...current, [row.id]: role }))}
          options={(['viewer', 'creator'] as const).map(value => ({ value, label: t('accounts.' + value) }))} /> },
        { title: t('common.actions'), render: (_, row) => {
          const role = chosenRoles[row.id];
          return row.verified_at ? <Button type="primary" loading={busy === row.id}
            disabled={!role || role === row.role || busy !== undefined}
            onClick={() => accountAction(row.id, role)}>
            {t(row.role === 'pending' ? 'accounts.approve' : 'common.save')}
          </Button> : <Button loading={busy === row.id} disabled={busy !== undefined}
            onClick={() => accountAction(row.id)}>{t('accounts.resend_verification')}</Button>;
        } },
      ]} />
  </Card>;
}

export function DeliverySettings({ csrf }: { csrf: string }) {
  const [data, setData] = useState<Usage>();
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    api<Usage>('/admin/delivery').then(result => { setData(result); setEmail(result.alert_email); })
      .catch(failure => setError(errorText(failure)));
  }, []);
  async function save() {
    setBusy(true);
    setSaved(false);
    setError('');
    try {
      await api('/admin/delivery', { method: 'PUT', body: { alert_email: email.trim() }, csrf });
      setSaved(true);
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return <Card title={t('delivery.title')} loading={!data && !error}>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    {saved && <Alert className="notice" type="success" showIcon message={t('delivery.saved')} />}
    {data && <>
      <Space direction="vertical" className="notice">
        {(['whatsapp', 'email_day', 'email_month'] as const).map(bucket =>
          <div key={bucket}>{t('delivery.' + bucket)} <bdi dir="ltr">
            {formatNumber(data[bucket])} / {formatNumber(data[`${bucket}_limit`])}
          </bdi></div>)}
      </Space>
      <Form layout="vertical" onFinish={save}>
        <Form.Item label={t('delivery.alert_email')} htmlFor="alert-email">
          <Input id="alert-email" dir="ltr" type="email" value={email} maxLength={254}
            onChange={event => { setEmail(event.target.value); setSaved(false); }} />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={busy}>{t('common.save')}</Button>
      </Form>
    </>}
  </Card>;
}
