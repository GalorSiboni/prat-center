import { Form, Input } from 'antd';
import { t } from './i18n';

export type PersonDetails = {
  first_name: string;
  last_name: string;
  personal_number: string;
  unit: string;
};

export function PersonFields() {
  return (['first_name', 'last_name', 'personal_number', 'unit'] as const).map(field => {
    const personalNumber = field === 'personal_number';
    return <Form.Item key={field} label={t('people.' + field)} name={field}
      rules={personalNumber
        ? [{ required: true, pattern: /^[0-9]{1,20}$/, message: t('people.invalid_personal_number') }]
        : [{ required: true, whitespace: true, message: t('errors.invalid_input') }]}>
      <Input dir={personalNumber ? 'ltr' : undefined} inputMode={personalNumber ? 'numeric' : undefined}
        maxLength={personalNumber ? 20 : field === 'unit' ? 120 : 60} />
    </Form.Item>;
  });
}
