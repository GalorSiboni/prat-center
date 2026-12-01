import { t } from './i18n';
import { Empty, Tag, Tooltip, theme } from 'antd';
import { ExclamationCircleOutlined } from '@ant-design/icons';

export const statuses = {
  pending_review: { label: t('status.pending_review'), color: 'orange' },
  open: { label: t('status.open'), color: 'blue' },
  in_progress: { label: t('status.in_progress'), color: 'purple' },
  waiting_for_info: { label: t('status.waiting_for_info'), color: 'gold' },
  resolved: { label: t('status.resolved'), color: 'green' },
  cancelled: { label: t('status.cancelled'), color: 'default' },
};
export type Status = keyof typeof statuses;
export type Answer = { label: string; value: string | boolean | null; kind: string };
const answerDate = new Intl.DateTimeFormat('he-IL', { dateStyle: 'medium', timeZone: 'UTC' });

export function answerText({ value, kind }: Answer) {
  if (value === null) return t('fields.no_answer');
  if (typeof value === 'boolean') return value ? t('common.yes') : t('common.no');
  if (kind === 'date') return answerDate.format(new Date(value + 'T00:00:00Z'));
  if (kind === 'number') return new Intl.NumberFormat('he-IL', { maximumFractionDigits: 6 }).format(Number(value));
  return value;
}
export type RequestSummary = {
  reference: string;
  event_type: string;
  event_active: boolean;
  status: Status;
  updated_at: string;
};
const dateFormat = new Intl.DateTimeFormat('he-IL', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Jerusalem',
});
export const formatDate = (date: string) => dateFormat.format(new Date(date));
export const formatNumber = new Intl.NumberFormat('he-IL').format;

export function StatusTag({ status }: { status: Status }) {
  const { label, color } = statuses[status];
  return <Tag color={color} className="status-tag">{label}</Tag>;
}

export function Reference({ value }: { value: string }) {
  return <bdi dir="ltr" className="reference">{value}</bdi>;
}

export function ReferenceMessage({ message, reference }: {
  message: 'chat.created' | 'requests.details_title' | 'requests.delete_description';
  reference: string;
}) {
  const [before, after] = t(message).split('{reference}');
  return <>{before}<Reference value={reference} />{after}</>;
}

export function NoResults({ text }: { text: string }) {
  return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={text} />;
}

export function InactiveEvent({ active }: { active: boolean }) {
  const { token } = theme.useToken();
  if (active) return null;
  const note = t('events.inactive_request_note');
  return <Tooltip title={note}>
    <span tabIndex={0} aria-label={note} style={{ color: token.colorError }}>
      <ExclamationCircleOutlined aria-hidden="true" />
    </span>
  </Tooltip>;
}
