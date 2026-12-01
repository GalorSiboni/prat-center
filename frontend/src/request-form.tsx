import { t } from './i18n';
import { useEffect, useState } from 'react';
import { Alert, Button, Form, Modal, Select, Spin } from 'antd';
import { api, errorText } from './api';
import { FormFields, serializeAnswers, type EventType, type FieldValue, type Person } from './form-fields';

export function NewRequest({ csrf, onClose, onCreated }: {
  csrf: string; onClose: () => void; onCreated: (id: number) => void;
}) {
  const [people, setPeople] = useState<Person[]>([]);
  const [events, setEvents] = useState<EventType[]>([]);
  const [personId, setPersonId] = useState<number>();
  const [eventId, setEventId] = useState<number>();
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  function load() {
    setLoading(true);
    setError('');
    setEventId(undefined);
    Promise.all([api<Person[]>('/admin/people'), api<EventType[]>('/admin/event-types')])
      .then(([people, events]) => { setPeople(people); setEvents(events.filter(event => event.active && event.live_version_id)); })
      .catch(e => setError(errorText(e))).finally(() => setLoading(false));
  }
  useEffect(load, []);
  const event = events.find(event => event.id === eventId);
  async function submit(values: Record<string, FieldValue>) {
    if (!personId || !event?.live_definition) return;
    setBusy(true);
    setError('');
    try {
      const request = await api<{ id: number }>('/admin/requests', {
        method: 'POST', csrf, body: {
          person_id: personId, event_type_id: event.id, form_version_id: event.live_version_id,
          answers: serializeAnswers(event.live_definition, values),
        },
      });
      onCreated(request.id);
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  return <Modal open title={t('requests.create')} footer={null} onCancel={() => { if (!busy) onClose(); }}>
    {error && <Alert className="notice" showIcon type="error" message={error}
      action={<Button size="small" onClick={load}>{t('requests.refresh_forms')}</Button>} />}
    {loading ? <Spin aria-label={t('requests.loading_forms')} /> : <>
      <Form layout="vertical">
        <Form.Item label={t('requests.choose_person')} htmlFor="submit-person">
          <Select id="submit-person" aria-label={t('requests.choose_person')} virtual={false} showSearch
            optionFilterProp="label" value={personId} onChange={setPersonId}
            options={people.map(person => ({ value: person.id, label: person.name }))}
            notFoundContent={t('people.no_matches')} disabled={busy} />
        </Form.Item>
        <Form.Item label={t('events.type')} htmlFor="submit-event">
          <Select id="submit-event" aria-label={t('events.type')} virtual={false} value={eventId} onChange={setEventId}
            options={events.map(event => ({ value: event.id, label: event.name }))}
            notFoundContent={t('events.no_published_forms')} disabled={busy} />
        </Form.Item>
      </Form>
      {event?.live_definition && <Form key={event.live_version_id} layout="vertical" onFinish={submit} disabled={busy}>
        <FormFields fields={event.live_definition} />
        <Button type="primary" htmlType="submit" disabled={!personId} loading={busy}>{t('requests.create')}</Button>
      </Form>}
    </>}
  </Modal>;
}
