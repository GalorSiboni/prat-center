import { t } from './i18n';
import { DatePicker, Form, Input, InputNumber, Radio, Select } from 'antd';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';

export type Kind = 'text' | 'long_text' | 'number' | 'date' | 'boolean' | 'select';
export type Choice = { id: string; label: string };
export type Field = { id: string; kind: Kind; label: string; required: boolean; choices: Choice[] };
export type EventType = {
  id: number; name: string; active: boolean; revision: number; live_version_id: number | null;
  live_version: number | null; live_definition: Field[] | null; draft_definition: Field[] | null;
  draft_name: string | null;
};
export type Person = { id: number; name: string; phone?: string | null };
export type FieldValue = string | boolean | Dayjs | null;

export const kinds: Record<Kind, string> = {
  text: t('fields.short_text'), long_text: t('fields.long_text'), number: t('fields.number'), date: t('fields.date'),
  boolean: t('fields.boolean'), select: t('fields.select'),
};

export function FormFields({ fields }: { fields: Field[] }) {
  return fields.map(field => <Form.Item key={field.id} name={field.id} label={field.label}
    rules={[{ required: field.required, message: t('fields.required') }]}>
    {field.kind === 'text' ? <Input maxLength={200} /> :
      field.kind === 'long_text' ? <Input.TextArea maxLength={2000} rows={3} /> :
      field.kind === 'number' ? <InputNumber stringMode className="full-width" /> :
      field.kind === 'date' ? <DatePicker format="DD/MM/YYYY" className="full-width" /> :
      field.kind === 'boolean' ? <Radio.Group options={[
        { value: true, label: t('common.yes') }, { value: false, label: t('common.no') },
      ]} /> :
      <Select virtual={false} options={field.choices.map(choice => ({ value: choice.id, label: choice.label }))} />}
  </Form.Item>);
}

export function serializeAnswers(fields: Field[], values: Record<string, FieldValue>) {
  return Object.fromEntries(fields.map(field => {
    const value = values[field.id];
    return [field.id, dayjs.isDayjs(value) ? value.format('YYYY-MM-DD') : value ?? null];
  }));
}
