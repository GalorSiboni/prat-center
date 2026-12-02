import { ExcelExport } from './excel-export';
import { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, Input, Popconfirm, Select, Space, Table, Tabs, Typography } from 'antd';
import { api, errorText } from './api';
import { t } from './i18n';
import { NoResults } from './shared';
import { useTablePagination } from './table-pagination';

export type Role = 'admin' | 'viewer' | 'creator';
export type Session = { csrf: string; role: Role };
type AssignableRole = Exclude<Role, 'admin'>;
type Account = { id: number; email: string; role: AssignableRole | 'pending' };
export function AccountAccess() {
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [busy, setBusy] = useState(false);
  async function submit(body: { email: string; password: string }) {
    setBusy(true);
    setError('');
    try {
      await api('/auth/signup', { method: 'POST', body });
      setSuccess(true);
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return <Card className="login-card">
    <Typography.Title level={1}>{t('accounts.signup')}</Typography.Title>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    {success ? <Alert className="notice" type="success" showIcon message={t('accounts.pending')} />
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
      </Form>}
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
  const users = useTablePagination(rows.filter(row => row.role !== 'pending'), loading);
  const pending = useTablePagination(rows.filter(row => row.role === 'pending'), loading);
  async function load() {
    setLoading(true);
    setError('');
    try { setRows(await api<Account[]>('/admin/accounts')); }
    catch (failure) { setError(errorText(failure)); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  async function accountAction(row: Account, role: AssignableRole | 'declined') {
    setError('');
    setSuccess('');
    setBusy(row.id);
    try {
      await api('/admin/accounts/' + row.id, { method: 'PATCH', body: { role }, csrf });
      setRows(current => role === 'declined'
        ? current.filter(account => account.id !== row.id)
        : current.map(account => account.id === row.id ? { ...account, role } : account));
      setSuccess(t(role === 'declined' ? 'accounts.declined' :
        row.role === 'pending' ? 'accounts.approved' : 'accounts.role_saved'));
    } catch (failure) { setError(errorText(failure)); }
    finally { setBusy(undefined); }
  }
  function accountTable(pagination: typeof users, awaiting: boolean) {
    return <>
      <div className="notice"><ExcelExport path="/admin/accounts" filename={awaiting ? 'pending-accounts' : 'users'}
        filters={{ pending: awaiting }} /></div>
      <Table rowKey="id" loading={loading} dataSource={pagination.rows} pagination={false}
      footer={() => pagination.footer} scroll={{ x: 560 }}
      locale={{ emptyText: <NoResults text={t(awaiting ? 'accounts.pending_empty' : 'accounts.empty')} /> }}
      columns={[
        { title: t('accounts.email'), render: (_, row) => <bdi dir="ltr">{row.email}</bdi> },
        { title: t('accounts.role'), render: (_, row) => <Select
          aria-label={t('accounts.choose_role') + ' ' + row.email}
          placeholder={t('accounts.choose_role')} virtual={false} className="full-width"
          value={chosenRoles[row.id] ?? (row.role === 'pending' ? undefined : row.role)}
          disabled={busy !== undefined}
          onChange={role => setChosenRoles(current => ({ ...current, [row.id]: role }))}
          options={(['viewer', 'creator'] as const).map(value => ({ value, label: t('accounts.' + value) }))} /> },
        { title: t('common.actions'), render: (_, row) => {
          const role = chosenRoles[row.id];
          return <Space wrap>
            <Button type="primary" loading={busy === row.id}
              disabled={!role || role === row.role || busy !== undefined}
              onClick={() => role && accountAction(row, role)}>
              {t(awaiting ? 'accounts.approve' : 'common.save')}
            </Button>
            {awaiting && <Popconfirm title={t('accounts.decline_confirm')}
              okText={t('common.yes')} cancelText={t('common.no')}
              onConfirm={() => accountAction(row, 'declined')}>
              <Button danger disabled={busy !== undefined}>{t('accounts.decline')}</Button>
            </Popconfirm>}
          </Space>;
        } },
      ]} />
    </>;
  }
  return <Card title={t('accounts.title')} extra={
    <Button onClick={load} loading={loading} disabled={busy !== undefined}>{t('common.refresh')}</Button>}>
    {error && <Alert className="notice" type="error" showIcon message={error} />}
    {success && <Alert className="notice" type="success" showIcon message={success} />}
    <Tabs items={[
      { key: 'users', label: t('accounts.users'), children: accountTable(users, false) },
      { key: 'pending', label: t('accounts.awaiting_approval'), children: accountTable(pending, true) },
    ]} />
  </Card>;
}
