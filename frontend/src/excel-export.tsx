import { useState } from 'react';
import { Alert, Button, DatePicker, Form, Modal } from 'antd';
import type { Dayjs } from 'dayjs';
import { t } from './i18n';

type Dates = { from_date?: Dayjs; to_date?: Dayjs };

export function ExcelExport({ path, filename, filters = {}, dates }: {
  path: string;
  filename: string;
  filters?: Record<string, string | number | boolean | undefined>;
  dates?: Dates;
}) {
  const [form] = Form.useForm<Dates>();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function download(values: Dates) {
    setBusy(true);
    setError('');
    try {
      const params = new URLSearchParams({ download: 'true' });
      for (const [key, value] of Object.entries(filters)) {
        if (value !== undefined && value !== '') params.set(key, String(value));
      }
      for (const [key, value] of Object.entries(values)) {
        if (value) params.set(key, value.format('YYYY-MM-DD'));
      }
      const response = await fetch('/api' + path + '?' + params);
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        setError(data?.code === 'errors.invalid_date_range' ? t('errors.invalid_date_range') : t('exports.failed'));
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = filename + '.xlsx';
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setOpen(false);
    } catch {
      setError(t('exports.failed'));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Button onClick={() => { setError(''); form.setFieldsValue({ from_date: dates?.from_date, to_date: dates?.to_date }); setOpen(true); }}>
      {t('exports.button')}
    </Button>
    <Modal open={open} title={t('exports.button')} onOk={form.submit} confirmLoading={busy}
      onCancel={() => { if (!busy) setOpen(false); }} okText={t('exports.download')} cancelText={t('common.cancel')} forceRender>
      {error && <Alert className="notice" type="error" showIcon message={error} />}
      <Form form={form} layout="vertical" onFinish={download} disabled={busy}>
        <Form.Item name="from_date" label={t('audit.from_date')}><DatePicker format="DD/MM/YYYY" className="full-width" /></Form.Item>
        <Form.Item name="to_date" label={t('audit.to_date')}><DatePicker format="DD/MM/YYYY" className="full-width" /></Form.Item>
      </Form>
    </Modal>
  </>;
}
