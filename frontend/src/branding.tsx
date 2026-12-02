import { t } from './i18n';
import { useState } from 'react';
import { Alert, Button, Card, Form, Input, Space, Spin, Typography, Upload } from 'antd';
import { api, errorText } from './api';

export type Branding = { name: string; has_logo: boolean; logo_revision: string | null; background_revision: string | null };
const MAX_LOGO_BYTES = 1024 * 1024;

export function logoUrl(branding: Branding | null) {
  return branding?.has_logo ? '/api/branding/logo?v=' + branding.logo_revision : undefined;
}

export function backgroundUrl(branding: Branding | null) {
  return branding?.background_revision ? '/api/branding/background?v=' + branding.background_revision : undefined;
}

export function Brand({ name, logo }: { name?: string; logo?: string }) {
  return <div className="brand-content">
    {logo && <img src={logo} alt="" />}
    <div><strong>{t('app.name')}</strong>{name && <span>{name}</span>}</div>
  </div>;
}

function readLogo(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error(t('branding.image_read_error')));
    reader.readAsDataURL(file);
  });
}

export function BrandingSettings({ csrf, branding, onUpdate, loadError, onRetry }: {
  csrf: string; branding: Branding | null; onUpdate: (value: Branding) => void;
  loadError: string; onRetry: () => void;
}) {
  if (!branding) return loadError
    ? <Alert type="error" showIcon message={loadError} action={<Button onClick={onRetry}>{t('common.retry')}</Button>} />
    : <Spin aria-label={t('branding.loading')} />;
  return <BrandingForm csrf={csrf} branding={branding} onUpdate={onUpdate} />;
}

function BrandingForm({ csrf, branding, onUpdate }: {
  csrf: string; branding: Branding; onUpdate: (value: Branding) => void;
}) {
  const [name, setName] = useState(branding.name);
  const [pendingLogo, setPendingLogo] = useState<string | null>();
  const [pendingBackground, setPendingBackground] = useState<string | null>();
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  const logo = pendingLogo === undefined ? logoUrl(branding) : pendingLogo ?? undefined;

  const background = pendingBackground === undefined ? backgroundUrl(branding) : pendingBackground ?? undefined;

  async function selectFile(file: File, setImage: (value: string) => void) {
    setError('');
    setSaved(false);
    if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > MAX_LOGO_BYTES) {
      setError(t('branding.file_requirements'));
      return;
    }
    setReading(true);
    try {
      const url = await readLogo(file);
      const image = new Image();
      image.src = url;
      await image.decode().catch(() => { throw new Error(t('branding.image_decode_error')); });
      setImage(url);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setReading(false);
    }
  }

  async function save() {
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      const updated = await api<Branding>('/admin/branding', {
        method: 'PUT', csrf, body: {
          name,
          logo_action: imageAction(pendingLogo),
          logo: pendingLogo?.split(',')[1],
          background_action: imageAction(pendingBackground),
          background_logo: pendingBackground?.split(',')[1],
        },
      });
      onUpdate(updated);
      setName(updated.name);
      setPendingLogo(undefined);
      setPendingBackground(undefined);
      setSaved(true);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function imageAction(image: string | null | undefined) {
    return image === undefined ? 'keep' : image === null ? 'remove' : 'replace';
  }

  function imageField(label: string, image: string | undefined, setImage: (value: string | null) => void) {
    return <Form.Item label={label} extra={t('branding.accepted_formats')}>
      <Space wrap>
        <Upload accept="image/png,image/jpeg" showUploadList={false} disabled={reading || busy}
          beforeUpload={file => { void selectFile(file, setImage); return false; }}>
          <Button loading={reading}>{image ? t('branding.replace_logo') : t('branding.choose_logo')}</Button>
        </Upload>
        {image && <Button disabled={reading || busy} onClick={() => {
          setImage(null);
          setSaved(false);
        }}>{t('branding.remove_logo')}</Button>}
      </Space>
    </Form.Item>;
  }

  return <>
    <div className="screen-heading"><Typography.Title level={1}>{t('branding.settings')}</Typography.Title></div>
    {error && <Alert type="error" className="notice" showIcon message={error} />}
    {saved && <Alert type="success" className="notice" showIcon message={t('branding.saved')} />}
    <div className="workspace-grid">
      <Card title={t('branding.name_and_logo')}>
        <Form layout="vertical" onFinish={save} disabled={busy}>
          <Form.Item label={t('branding.display_name')} htmlFor="branding-name">
            <Input id="branding-name" maxLength={60} value={name} onChange={event => {
              setName(event.target.value);
              setSaved(false);
            }} />
          </Form.Item>
          {imageField(t('branding.logo'), logo, setPendingLogo)}
          {imageField(t('branding.background_logo'), background, setPendingBackground)}
          <Button type="primary" htmlType="submit" loading={busy}
            disabled={reading || (name === branding.name && pendingLogo === undefined && pendingBackground === undefined)}>{t('branding.save_changes')}</Button>
        </Form>
      </Card>
      <Card title={t('common.preview')}>
        <Brand name={name.trim()} logo={logo} />
        {background && <div className="branding-background-preview">
          <img src={background} className="workspace-background" alt="" />
        </div>}
      </Card>
    </div>
  </>;
}
